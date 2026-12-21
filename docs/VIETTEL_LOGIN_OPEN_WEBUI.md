# Đăng nhập SĐT + OTP qua Gateway trong Open WebUI

Đối chiếu hai tài liệu `LUONG_DANG_NHAP_VA_API_MAIN_WORKSPACE.md` và `ViettelAgent-luong-goi-model.md`
(viết cho app Electron OpenWorkVAI) với source Open WebUI, và những gì đã bổ sung.

## Bật tính năng

Đặt `VIETTEL_AI_BASE_URL` trong `.env` (xem `.env.example`) là đủ. `VIETTEL_LOGIN=off` để quay về đăng nhập email/mật khẩu.
Khi bật, backend tự thêm gateway vào danh sách kết nối OpenAI-compatible, dùng token của từng người dùng.

## Ánh xạ kiến trúc

| App Electron | Open WebUI |
|---|---|
| Main process giữ `token` trong RAM, UI không thấy | Backend giữ token; trình duyệt chỉ nhận phiên Open WebUI |
| `refreshToken` mã hóa bằng `safeStorage`, file `gateway-session.bin` | Bảng `viettel_gateway_session`, mã hóa Fernet (khóa `OAUTH_SESSION_TOKEN_ENCRYPTION_KEY`/`WEBUI_SECRET_KEY`) |
| `gateway-pin` loopback gắn `Authorization: Bearer` | `auth_type = viettel_gateway` trong `utils/headers.py` gắn Bearer của người dùng hiện tại |
| Timer làm mới trước 60s, `powerMonitor.resume` | Làm mới khi dùng nếu còn < 60s (không có tiến trình nền) |
| Tách dữ liệu theo SĐT (`accounts/<8-hex>`) | Mỗi SĐT là một tài khoản Open WebUI riêng (email nội bộ `<sđt>@viettel-gateway.local`) |

## Đối chiếu từng mục

| Mục trong tài liệu | Trạng thái |
|---|---|
| Chuẩn hóa SĐT `0[35789]\d{8}` (đổi `+84`/`84`) | Đã có (backend `normalize_phone`, frontend `normalizePhone`); thêm nhận `912345678` vì ô nhập có tiền tố +84 |
| `POST /phone/send-otp`, nút gửi lại 60s, hạn mã 5 phút | Đã có (`VIETTEL_OTP_RESEND_SECONDS`, `VIETTEL_OTP_TTL_MINUTES`), đếm ngược trên UI |
| `POST /phone/verify-otp` → `{token, refreshToken, user}` | Đã có; `refreshToken` fallback từ `Set-Cookie` |
| 404 `notRegistered` → màn Đăng ký | Đã có (UI tự chuyển) |
| Tỉnh/đơn vị, trường đăng ký không bắt buộc, `provinceId`+`departmentId` chỉ gửi khi đủ cặp | Đã có |
| `POST /register/send-otp`, `/register/verify-otp` | Đã có |
| `POST /refresh`; 401/403 xóa phiên; lỗi mạng giữ phiên | Đã có (lỗi mạng: dùng tiếp token còn hạn) |
| Làm mới trước `SEND_MARGIN` 10s khi gọi model; chống dồn lệnh | Đã có (khóa theo người dùng, 1 lần refresh cho nhiều request song song) |
| Gateway 401 → `tokenRejected()` ≤ 1 lần/30s, replay 1 lần | Đã có cho `/chat/completions` |
| `POST /logout` nền, xóa phiên ngay | Đã có (gắn vào `/auths/signout`) |
| Chuẩn hóa `user`: `id`/`_id`, `mobile_phone`, bỏ tên/email mặc định `user_<sđt>`, `email_<sđt>@...` | Đã có |
| Ánh xạ lỗi `not_registered`, `already_registered`, `invalid`/`wrong_code`, `rejected`, `rate_limited`, `server`, `network` | Đã có (trả `{detail, code}`) |
| `VIETTEL_AI_BASE_IP` (nối thẳng IP, giữ Host/SNI) | Đã có (resolver cố định, gọi API đăng nhập) |
| `X-User-Id: <prefix>_<sđt>_<email>_<họ-tên>` bỏ dấu, `X-Trace-Tags` | Đã có (`VIETTEL_TRACE_*`) |
| 429 `user_tpd_limit`/`budget_exceeded` → HTTP 402 | Đã có cho `/chat/completions` |
| Giới hạn tần suất | Thêm mới: theo SĐT, theo IP, và chống dò mã OTP |

## Chưa làm (khác kiến trúc hoặc chưa cần)

- **Alias model → model thật, prompt OCR (`PaddleOCR`, `mineru`), `chat_template_kwargs`**: thuộc plugin của OpenCode Engine, Open WebUI không có tầng này.
- **`withStallTimeout` (45s/120s), `maskGatewayResponse`, `hideDefaultGateway`, `POST /viettel-ai/context-limit`, `explainProxyUploadBlock`**: cũng thuộc engine. Chưa port.
- **`DELETE /viettel-ai/account-access`, `VIETTEL_LOGIN=cas`, `VIETTEL_CHATLOG_URL`/`chatLogPin`, `hubUsage`/`hubKeyInfo`**: không áp dụng cho web.
- **Replay 401 cho embeddings, STT/TTS, ảnh**: mới làm cho chat completions; các đường khác vẫn làm mới theo hạn token.
- **Model người dùng tự thêm**: đi thẳng tới URL và key của họ, không gắn token phiên (đúng như tài liệu).

## Khác biệt cần biết

- Mỗi người dùng có **một** phiên gateway. Đăng xuất ở một thiết bị thu hồi phiên gateway, thiết bị khác sẽ báo lỗi khi gọi model cho tới khi đăng nhập lại.
- Tài khoản đầu tiên đăng nhập trở thành admin (như Open WebUI nguyên bản). Dùng `VIETTEL_ADMIN_PHONES` để chỉ định admin theo SĐT.
- Tài khoản email/mật khẩu cũ vẫn đăng nhập được qua liên kết "Đăng nhập bằng email" (khi `ENABLE_LOGIN_FORM=true`).
- Phiên Open WebUI có thể sống lâu hơn `refreshToken` (~7 ngày). Khi đó gọi model trả 401 cho tới khi đăng nhập lại.
