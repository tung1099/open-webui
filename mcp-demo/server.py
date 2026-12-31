"""Máy chủ MCP demo: tra cứu nhân sự và lịch họp. Dữ liệu giả nằm trong du_lieu.json.

Chạy ở thư mục open-webui:  backend/.venv/bin/python mcp-demo/server.py
Địa chỉ để thêm vào app:    http://127.0.0.1:9500/mcp
"""

import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

PORT = 9500
DATA = Path(__file__).with_name('du_lieu.json')
WEEKDAYS = ['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']

mcp = MCPServer('cong-ty-demo')

# Kiểu dữ liệu dùng chung. Phần mô tả trong Field là thứ AI đọc để biết điền gì.
Day = Annotated[str, Field(description='"hôm nay", "mai", "ngày kia", hoặc ngày dạng 2026-12-31 hay 31/12/2026')]
Time = Annotated[str, Field(description='Giờ dạng 24h, ví dụ 14:00')]


# ---------- Phần lấy dữ liệu: sau này thay bằng API hoặc cơ sở dữ liệu thật ----------


def load(name: str) -> list[dict]:
    """Đọc lại file ở mỗi lần gọi, nên sửa du_lieu.json là có tác dụng ngay."""
    return json.loads(DATA.read_text(encoding='utf-8'))[name]


def meetings_on(day: date) -> list[dict]:
    """Lịch họp của một ngày. Dữ liệu giả ghi "sau mấy ngày" tính từ hôm nay để demo lúc nào cũng có lịch."""
    offset = (day - date.today()).days
    found = [m for m in load('lich_hop') if m.pop('sau_may_ngay') == offset]
    return sorted(found, key=lambda m: m['tu'])


# ---------- Vài hàm phụ. ToolError là lỗi AI đọc được nội dung; lỗi khác AI chỉ thấy "Error executing tool" ----------


def words(text: str) -> set[str]:
    """Tách từ, bỏ dấu: "Nguyễn Văn An" -> {nguyen, van, an}, để gõ không dấu vẫn tìm được."""
    plain = unicodedata.normalize('NFD', text.lower().replace('đ', 'd'))
    return set(re.findall(r'[a-z0-9]+', ''.join(c for c in plain if not unicodedata.combining(c))))


def matches(query: str, *texts: str) -> bool:
    return words(query) <= words(' '.join(texts))


def read_day(text: str) -> date:
    near = {'hom nay': 0, 'mai': 1, 'ngay mai': 1, 'ngay kia': 2}
    for name, offset in near.items():
        if words(text) == words(name):
            return date.today() + timedelta(days=offset)
    for form in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(text.strip(), form).date()
        except ValueError:
            pass
    raise ToolError(f'Không hiểu ngày "{text}". Hãy dùng "hôm nay", "mai" hoặc dạng 2026-12-31.')


def read_time(text: str) -> str:
    try:
        return datetime.strptime(text.strip(), '%H:%M').strftime('%H:%M')
    except ValueError:
        raise ToolError(f'Không hiểu giờ "{text}". Hãy dùng dạng 14:00.') from None


def show_day(day: date) -> str:
    return f'{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}'


# ---------- Các công cụ. Mỗi hàm có @mcp.tool() là một công cụ AI gọi được ----------


@mcp.tool()
def tim_nhan_su(
    tu_khoa: Annotated[str, Field(description='Tên, mã nhân viên hoặc chức vụ, không kèm anh/chị')] = '',
    phong_ban: Annotated[str, Field(description='Tên phòng ban, ví dụ Kỹ thuật')] = '',
) -> dict[str, Any]:
    """Tìm nhân viên trong công ty: phòng ban, chức vụ, email, máy lẻ, chỗ ngồi. Bỏ trống cả hai ô để lấy tất cả."""
    found = [
        p
        for p in load('nhan_su')
        if matches(tu_khoa, p['ten'], p['ma'], p['chuc_vu']) and matches(phong_ban, p['phong_ban'])
    ]
    return {'so_nguoi': len(found), 'nhan_su': found}


@mcp.tool()
def xem_lich_hop(
    ngay: Day = 'hôm nay',
    nguoi: Annotated[str, Field(description='Chỉ lấy cuộc họp có người này chủ trì hoặc tham gia')] = '',
    phong: Annotated[str, Field(description='Chỉ lấy cuộc họp ở phòng này, ví dụ Hoa Mai')] = '',
) -> dict[str, Any]:
    """Xem lịch họp của công ty trong một ngày, có thể lọc theo người hoặc phòng họp."""
    day = read_day(ngay)
    found = [
        m
        for m in meetings_on(day)
        if any(matches(nguoi, name) for name in [m['chu_tri'], *m['tham_gia']]) and matches(phong, m['phong'])
    ]
    return {'ngay': show_day(day), 'so_cuoc_hop': len(found), 'lich_hop': found}


@mcp.tool()
def tim_phong_trong(
    tu_gio: Time,
    den_gio: Time,
    ngay: Day = 'hôm nay',
    so_nguoi: Annotated[int, Field(description='Số người dự họp', ge=1)] = 1,
) -> dict[str, Any]:
    """Tìm phòng họp còn trống trong một khung giờ và đủ chỗ ngồi."""
    day, start, end = read_day(ngay), read_time(tu_gio), read_time(den_gio)
    if start >= end:
        raise ToolError('Giờ kết thúc phải sau giờ bắt đầu.')
    busy = {m['phong'] for m in meetings_on(day) if m['tu'] < end and start < m['den']}
    free = [r for r in load('phong_hop') if r['ten'] not in busy and r['suc_chua'] >= so_nguoi]
    return {'ngay': show_day(day), 'khung_gio': f'{start}-{end}', 'phong_trong': free}


if __name__ == '__main__':
    print(f'Máy chủ MCP demo đang chạy: http://127.0.0.1:{PORT}/mcp (bấm Ctrl+C để dừng)', flush=True)
    mcp.run(transport='streamable-http', host='127.0.0.1', port=PORT)
