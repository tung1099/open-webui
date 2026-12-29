"""Run with: python -m unittest open_webui.test.test_workflow_mail (from backend/)."""

import io
import unittest
import zipfile
from email.message import EmailMessage
from xml.etree import ElementTree

from open_webui.utils.workflow_mail import _describe, to_html, to_word


class MailTest(unittest.TestCase):
    def test_message_as_an_item(self):
        message = EmailMessage()
        message['From'], message['To'] = 'Nguyễn An <an@example.com>', 'toi@example.com'
        message['Subject'], message['Date'] = 'Gửi báo giá trước thứ Sáu', 'Tue, 29 Dec 2026 09:30:00 +0700'
        message.set_content('<style>p{}</style><p>Chào anh,</p><p>&gt; cũ</p><p>Gửi giúp em</p>', subtype='html')
        message.add_attachment(b'x', maintype='application', subtype='pdf', filename='báo giá.pdf')
        mail = _describe(message.as_bytes(), rb'1 (UID 7 X-GM-MSGID 255 X-GM-LABELS ("\\Inbox" "\\Sent") BODY[]<0> {9}')
        self.assertEqual(mail['from'], 'Nguyễn An <an@example.com>')
        self.assertEqual(mail['subject'], 'Gửi báo giá trước thứ Sáu')
        self.assertEqual(mail['text'], 'Chào anh,\nGửi giúp em')
        self.assertEqual(mail['attachments'], ['báo giá.pdf'])
        self.assertEqual(mail['link'], 'https://mail.google.com/mail/#all/ff')
        self.assertTrue(mail['sent'])

    def test_broken_messages_do_not_stop_the_rest(self):
        for raw in (
            b'',
            'Subject: =?utf-8?B?!!!?=\nDate: hôm qua\nFrom: @@\n\nx'.encode(),
            b'Content-Type: text/plain; charset=khong-co\n\nabc',
            b'Content-Type: multipart/mixed; boundary=a\n\n--a\nContent-Type: text/plain\n\ncut of',
        ):
            self.assertIn('text', _describe(raw, b'1 (UID 1'))

    def test_markup_and_images_stay_text(self):
        page = to_html('![x](https://evil.example/?d=1) <img src=https://evil.example> <script>a</script>\n\n**đậm**')
        self.assertNotIn('<img', page)
        self.assertNotIn('<script', page)
        self.assertIn('<strong>đậm</strong>', page)

    def test_word_file_has_headings_lists_and_tables(self):
        text = '# Báo cáo & kết quả\nViệc:\n- **Một** <b>\n  - Con\n- Hai\n\n1. A\n2. B\n\n| Việc | Hạn |\n|---|---|\n| X | 30/12 |\x0b'
        with zipfile.ZipFile(io.BytesIO(to_word(to_html(text)))) as archive:
            for name in archive.namelist():
                ElementTree.fromstring(archive.read(name))
            body = ElementTree.fromstring(archive.read('word/document.xml'))
        w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        lines = [''.join(t.text for t in p.iter(f'{w}t')).strip() for p in body.iter(f'{w}p')]
        self.assertEqual(
            [line for line in lines if line],
            ['Báo cáo & kết quả', 'Việc:', '•Một <b>', '•Con', '•Hai', '1.A', '2.B', 'Việc', 'Hạn', 'X', '30/12'],
        )
        self.assertEqual(len(list(body.iter(f'{w}tbl'))), 1)

    def test_word_links_open_web_addresses_only(self):
        page = to_html('[Mở **thư**](https://a.example/#all/1?x=1&y=2) [không](javascript:alert(1))')
        with zipfile.ZipFile(io.BytesIO(to_word(page))) as archive:
            body = ElementTree.fromstring(archive.read('word/document.xml'))
        w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        links = {''.join(t.text for t in f.iter(f'{w}t')): f.get(f'{w}instr') for f in body.iter(f'{w}fldSimple')}
        self.assertEqual(links, {'Mở thư': 'HYPERLINK "https://a.example/#all/1?x=1&y=2"'})


if __name__ == '__main__':
    unittest.main()
