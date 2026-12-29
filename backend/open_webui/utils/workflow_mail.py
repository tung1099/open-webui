"""Gmail for workflows: reading over IMAP and sending over SMTP, with an app password.

Everything here blocks, so callers run it in a thread. Reading never changes the mailbox: the folder is
opened read-only and messages are peeked at, so they stay unread.
"""

import email
import html
import imaplib
import io
import re
import smtplib
import ssl
import zipfile
from email.message import EmailMessage
from email.policy import default
from email.utils import formatdate, make_msgid
from xml.sax.saxutils import escape

from bs4 import BeautifulSoup, NavigableString
from open_webui.utils.workflow_engine import Refused, WorkflowError

IMAP = ('imap.gmail.com', 993)
SMTP = ('smtp.gmail.com', 465)
TIMEOUT = 60
# Enough for the text, which comes before the attachments, without downloading those.
PART_BYTES = 200_000
TEXT_CHARS = 10_000

REFUSED = (
    'Gmail từ chối đăng nhập. Kiểm tra địa chỉ và mật khẩu ứng dụng trong Khóa truy cập. '
    'Mật khẩu ứng dụng mất hiệu lực khi bạn đổi mật khẩu Google hoặc tắt xác minh hai bước.'
)


# Reading


def read_mail(address: str, password: str, query: str, limit: int) -> tuple[list[dict], int]:
    """The newest messages a Gmail search finds, newest first, and how many it found."""
    try:
        with imaplib.IMAP4_SSL(*IMAP, ssl_context=ssl.create_default_context(), timeout=TIMEOUT) as box:
            try:
                box.login(address, password)
            except imaplib.IMAP4.error:
                raise Refused(REFUSED) from None
            _ok(box.select(_all_mail(box), readonly=True))
            # Sent as a literal, so nothing in the search can end the command.
            box.literal = query.encode()
            found = _ok(box.uid('SEARCH', 'CHARSET', 'UTF-8', 'X-GM-RAW'))[0].split()
            newest = found[-limit:]
            if not newest:
                return [], 0
            fields = f'(UID X-GM-MSGID X-GM-LABELS BODY.PEEK[]<0.{PART_BYTES}>)'
            parts = _ok(box.uid('FETCH', b','.join(newest).decode(), fields))
    except WorkflowError:
        raise
    except (OSError, imaplib.IMAP4.error) as e:
        raise WorkflowError(f'Không đọc được Gmail ({type(e).__name__}). Thử lại sau.') from None
    mails = {}
    for index, part in enumerate(parts):
        if isinstance(part, tuple):
            # What follows the message on the wire may hold more of its fields.
            after = parts[index + 1] if index + 1 < len(parts) and isinstance(parts[index + 1], bytes) else b''
            fields = part[0] + after
            if uid := re.search(rb'\bUID (\d+)', fields):
                mails[uid[1]] = _describe(part[1], fields)
    return [mails[uid] for uid in reversed(newest) if uid in mails], len(found)


def _ok(reply: tuple) -> list:
    status, data = reply
    if status != 'OK':
        raise WorkflowError('Gmail không thực hiện được yêu cầu. Kiểm tra lại cú pháp tìm kiếm.')
    return [part for part in data if part is not None] or [b'']


def _all_mail(box: imaplib.IMAP4) -> str:
    """Gmail names this folder in the account's language, but marks it the same way in all of them."""
    for line in _ok(box.list()):
        folder = re.match(rb'\(([^)]*)\) (?:"[^"]*"|NIL) (.+)', line) if isinstance(line, bytes) else None
        if folder and rb'\All' in folder[1].split():
            return folder[2].decode()
    raise Refused(
        'Không thấy thư mục Tất cả thư. Trong Gmail, mở Cài đặt → Nhãn và bật “Hiển thị trong IMAP” cho Tất cả thư.'
    )


def _describe(raw: bytes, fields: bytes) -> dict:
    message = email.message_from_bytes(raw, policy=default)

    def header(name: str) -> str:
        # Senders write headers that the parser gives up on.
        try:
            return ' '.join(str(message[name] or '').split())
        except Exception:
            return ''

    try:
        date = message['Date'].datetime.astimezone().isoformat(timespec='minutes')
    except Exception:
        date = ''
    id = re.search(rb'X-GM-MSGID (\d+)', fields)
    return {
        'date': date,
        'sent': rb'\Sent' in fields,
        'from': header('From'),
        'to': header('To'),
        'cc': header('Cc'),
        'subject': header('Subject'),
        'text': _text(message),
        'attachments': [name for part in message.walk() if (name := _filename(part))],
        'link': f'https://mail.google.com/mail/#all/{int(id[1]):x}' if id else '',
    }


def _filename(part) -> str | None:
    try:
        return part.get_filename()
    except Exception:
        return None


def _text(message: EmailMessage) -> str:
    try:
        body = message.get_body(('plain', 'html'))
        text = body.get_content() if body else ''
        if body and body.get_content_type() == 'text/html':
            page = BeautifulSoup(text, 'html.parser')
            for hidden in page(['style', 'script', 'head']):
                hidden.decompose()
            text = page.get_text('\n')
    except Exception:
        return ''
    # Quoted replies repeat messages that are found on their own.
    lines = [line.strip() for line in text.splitlines() if not line.lstrip().startswith('>')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()[:TEXT_CHARS]


# Sending


def send_mail(address: str, password: str, to: list[str], subject: str, text: str, word: str | None) -> None:
    """Send Markdown as an email, and as a Word file named `word` when that is given."""
    page = to_html(text)
    message = EmailMessage()
    message['From'], message['To'], message['Subject'] = address, ', '.join(to), subject
    message['Date'], message['Message-ID'] = formatdate(localtime=True), make_msgid(domain='gmail.com')
    message.set_content(text)
    message.add_alternative(f'<div style="font:15px/1.55 Arial,sans-serif">{page}</div>', subtype='html')
    if word:
        message.add_attachment(
            to_word(page),
            maintype='application',
            subtype='vnd.openxmlformats-officedocument.wordprocessingml.document',
            filename=word,
        )
    try:
        with smtplib.SMTP_SSL(*SMTP, context=ssl.create_default_context(), timeout=TIMEOUT) as server:
            server.login(address, password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise Refused(REFUSED) from None
    except smtplib.SMTPRecipientsRefused:
        raise WorkflowError('Gmail không nhận địa chỉ người nhận. Kiểm tra lại địa chỉ.') from None
    except (OSError, smtplib.SMTPException) as e:
        raise WorkflowError(f'Không gửi được email ({type(e).__name__}).') from None


def to_html(text: str) -> str:
    """Markdown as HTML. The text may come from a model that read strangers' mail, so markup and images,
    which would call an address as soon as the email is opened, stay plain text."""
    from markdown import markdown

    safe = html.escape(text, quote=False).replace('![', '[')
    # Markdown wants a blank line before a list, which models leave out.
    safe = re.sub(r'(?m)^(?!\s*(?:[-*+]|\d+\.)\s)(.*\S.*)\n(?=\s*(?:[-*+]|\d+\.)\s)', r'\1\n\n', safe)
    return markdown(safe, extensions=['tables', 'sane_lists'], tab_length=2)


_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_PACKAGE = {
    '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    + ''.join(
        f'<Override PartName="/word/{part}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml"/>'
        for part, kind in (('document', 'document.main'), ('styles', 'styles'))
    )
    + '</Types>',
    '_rels/.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="r1" Target="word/document.xml" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/></Relationships>',
    'word/_rels/document.xml.rels': '<Relationships '
    'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="styles.xml" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"/></Relationships>',
    'word/styles.xml': f'<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="26"/>'
    '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="288" w:lineRule="auto"/></w:pPr>'
    '</w:pPrDefault></w:docDefaults>'
    + ''.join(
        f'<w:style w:type="paragraph" w:styleId="Heading{level}"><w:name w:val="heading {level}"/><w:pPr><w:keepNext/>'
        f'<w:spacing w:before="240"/><w:outlineLvl w:val="{level - 1}"/></w:pPr><w:rPr><w:b/><w:sz w:val="{size}"/>'
        '</w:rPr></w:style>'
        for level, size in ((1, 34), (2, 30), (3, 26))
    )
    + '</w:styles>',
}


def to_word(page: str) -> bytes:
    """A .docx of the HTML that `to_html` makes: headings, paragraphs, lists and tables."""

    def runs(node, bold=False, italic=False) -> str:
        if isinstance(node, NavigableString):
            text = re.sub(r'\s+', ' ', str(node))
            style = ('<w:b/>' if bold else '') + ('<w:i/>' if italic else '')
            return f'<w:r><w:rPr>{style}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>' if text else ''
        if node.name == 'br':
            return '<w:r><w:br/></w:r>'
        inner = ''.join(runs(c, bold or node.name in ('strong', 'b', 'th'), italic or node.name == 'em') for c in node)
        if node.name == 'a' and re.fullmatch(r'https?://[^\s"\\]+', href := node.get('href') or ''):
            inner = inner.replace('<w:rPr>', '<w:rPr><w:color w:val="0563C1"/><w:u w:val="single"/>')
            return f'<w:fldSimple w:instr="HYPERLINK &quot;{escape(href)}&quot;">{inner}</w:fldSimple>'
        return inner

    def paragraph(content: str, layout: str = '') -> str:
        return f'<w:p><w:pPr>{layout}</w:pPr>{content}</w:p>'

    def items(list_, depth: int) -> str:
        found = ''
        for number, item in enumerate(list_.find_all('li', recursive=False), 1):
            nested = [child for child in item.children if child.name in ('ul', 'ol')]
            mark = f'{number}.' if list_.name == 'ol' else '•'
            text = ''.join(runs(child) for child in item.children if child not in nested).strip()
            start = 360 * (depth + 1)
            layout = f'<w:tabs><w:tab w:val="left" w:pos="{start}"/></w:tabs><w:ind w:left="{start}" w:hanging="360"/>'
            found += paragraph(f'<w:r><w:t>{mark}</w:t></w:r><w:r><w:tab/></w:r>{text}', layout)
            found += ''.join(items(child, depth + 1) for child in nested)
        return found

    def table(node) -> str:
        sides = ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')
        lines = ''.join(f'<w:{side} w:val="single" w:sz="4" w:color="999999"/>' for side in sides)
        rows = [[paragraph(runs(cell)) for cell in row.find_all(['th', 'td'])] for row in node.find_all('tr')]
        grid = '<w:gridCol/>' * max(map(len, rows), default=1)
        body = ''.join('<w:tr>' + ''.join(f'<w:tc>{cell}</w:tc>' for cell in row) + '</w:tr>' for row in rows)
        properties = f'<w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{lines}</w:tblBorders></w:tblPr>'
        return f'<w:tbl>{properties}<w:tblGrid>{grid}</w:tblGrid>{body}</w:tbl>' + paragraph('')

    def block(node) -> str:
        if isinstance(node, NavigableString):
            return paragraph(runs(node)) if node.strip() else ''
        if node.name in ('ul', 'ol'):
            return items(node, 0)
        if node.name == 'table':
            return table(node)
        if node.name == 'blockquote':
            return ''.join(map(block, node.children))
        if heading := re.fullmatch(r'h(\d)', node.name):
            return paragraph(runs(node), f'<w:pStyle w:val="Heading{min(int(heading[1]), 3)}"/>')
        return paragraph(runs(node))

    # Characters that XML has no place for would make the file unreadable.
    page = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', page)
    body = ''.join(map(block, BeautifulSoup(page, 'html.parser').children))
    paper = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1418"/></w:sectPr>'
    parts = {**_PACKAGE, 'word/document.xml': f'<w:document {_W}><w:body>{body}{paper}</w:body></w:document>'}
    file = io.BytesIO()
    with zipfile.ZipFile(file, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, xml in parts.items():
            archive.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + xml)
    return file.getvalue()
