# Luồng Đăng Nhập & API 


## 1. Tổng quan

- **Phương thức duy nhất:** Đăng nhập **SĐT + OTP qua Gateway** (luồng SSO Viettel AI / Model Hub đang ẩn).
- **Vai trò Gateway:** Gửi/kiểm OTP với SSO, quản lý tài khoản, cấp và làm mới phiên. App không tự kiểm mã, không giữ bảng phiên cục bộ.
- **Bảo mật token:**
  - `token` (JWT, ~15 phút) chỉ nằm trong bộ nhớ tiến trình chính Electron, **không** đưa xuống UI hay engine.
  - `refreshToken` (~7 ngày) được mã hóa bằng kho khóa hệ điều hành (`safeStorage`) và lưu tại `<userData gốc>/auth/gateway-session.bin`.
- **Gọi mô hình AI:** Mọi request tới gateway đi qua **cầu nối loopback (`gateway-pin`)** ở tiến trình chính để tự động gắn `Authorization: Bearer <token>`.

---

## 2. Luồng đăng nhập & vòng đời phiên

```
UI (Renderer)          Main Process (Electron)              Gateway (/desktop/api/auth)
     │                           │                                      │
     │── otpSend {phone} ───────►│── POST /phone/send-otp ─────────────►│
     │                           │◄── 200 OK (hoặc 404 notRegistered) ──│
     │   [Nếu 404: sang Đăng ký] │                                      │
     │◄── expiresAt, resendAt ───│                                      │
     │                           │                                      │
     │── otpVerify {phone,code} ►│── POST /phone/verify-otp ───────────►│
     │                           │◄── 200 {token, refreshToken, user} ──│
     │                           │── Mã hóa lưu refreshToken            │
     │                           │── Nạp token vào gateway-pin          │
     │                           │── Kiểm hồ sơ dữ liệu theo SĐT        │
     │◄── phase: signed_in ──────│                                      │
```

### 2.1. Đăng nhập (số đã có tài khoản)
1. Chuẩn hóa SĐT Việt Nam về `0[35789]\d{8}` (tự đổi `+84`/`84` → `0`).
2. Gọi `POST /phone/send-otp` (app khóa nút gửi lại trong `60s`, đếm ngược hạn mã `5 phút`).
3. Nhập 6 chữ số → gọi `POST /phone/verify-otp` → nhận `{ token, refreshToken, user }`.
4. Lưu `refreshToken` đã mã hóa, nạp `token` vào `gateway-pin`, gửi `DELETE /viettel-ai/account-access` tới local server để dùng gateway mặc định, chuyển sang trạng thái `signed_in`.

### 2.2. Đăng ký (số chưa có tài khoản)
1. Khi `POST /phone/send-otp` trả `404` (`errorCode: "notRegistered"`), UI tự chuyển sang màn **Đăng ký tài khoản**.
2. UI tải danh sách tỉnh (`GET /phone/register/provinces`) và đơn vị theo tỉnh đã chọn (`GET /phone/register/departments?provinceId=...`).
3. Người dùng điền thông tin (tất cả đều không bắt buộc: `fullName`, `email`, cặp `provinceId` + `departmentId`) và tích đồng ý.
4. Gọi `POST /phone/register/send-otp` → nhập OTP → `POST /phone/register/verify-otp` → nhận phiên và vào app như luồng đăng nhập.

### 2.3. Khôi phục & làm mới phiên
- **Mở lại app:** Đọc và giải mã `auth/gateway-session.bin` → gọi `POST /refresh`.
  - Thành công: xoay token mới và ghi đè tệp phiên.
  - `401`/`403`: xóa tệp phiên, đưa về màn đăng nhập.
  - Lỗi mạng/5xx: vẫn vào app bằng hồ sơ đã lưu và hẹn thử lại sau `30s`.
- **Trong lúc dùng:** Tự làm mới trước hạn **1 phút** (hạn tính theo `exp - iat` trên đồng hồ máy để tránh lệch giờ, fallback `15 phút`). Khi máy thức dậy (`powerMonitor.resume`) mà token còn `< 1 phút`, gọi refresh ngay.

### 2.4. Gắn token vào lượt gọi mô hình (`gateway-pin`)
- Khi khởi động, `applyGatewayPin(..., { always: true })` dựng HTTP proxy loopback và đổi `VIETTEL_AI_BASE_URL` sang `http://127.0.0.1:<port>/v1` (nếu cấu hình `VIETTEL_AI_BASE_IP`, proxy nối thẳng tới IP nhưng giữ nguyên tên miền cho `Host`/SNI).
- Với mọi request ngoài `/desktop/api/auth/*`:
  - Nếu token còn `< 10s`, chờ `ensureFresh()` (tối đa `15s`) rồi thay `Authorization: Bearer <token>`.
  - Nếu gateway trả `401`, cầu nối gọi `tokenRejected()` (tối đa 1 lần / `30s`) và gửi lại request đúng **1 lần** (áp dụng cho body ≤ `32 MB`).
  - Các API `/desktop/api/auth/*` đi nguyên qua cầu nối, không tự gắn token.
- Nếu `VIETTEL_CHATLOG_URL` trỏ tới máy chủ khác gateway, `chatLogPin` dựng cầu nối thứ hai dùng chung token (nhưng 401 từ service log không kích hoạt refresh phiên app).

### 2.5. Đăng xuất
1. Bỏ token khỏi cầu nối, xóa `gateway-session.bin`, đưa trạng thái về `signed_out` ngay (UI không phải chờ mạng).
2. Chạy nền `POST /logout` với `Authorization: Bearer <token>` và body `{ refreshToken }`. Nếu access token đã hết hạn thì refresh 1 lần trước khi gọi `logout`. Lỗi mạng chỉ ghi log, không chặn đăng xuất.

### 2.6. Tách dữ liệu theo SĐT
- Mỗi SĐT chuẩn hóa (`0xxxxxxxxx`) có một thư mục dữ liệu riêng (`account-profiles.json` ở gốc máy; chủ dữ liệu cũ dùng tiếp gốc máy, SĐT khác ở `accounts/<8-hex>`).
- Nếu SĐT vừa đăng nhập khác hồ sơ đang mở: app chỉ lưu `gateway-session.bin`, **không** nạp token cho tiến trình hiện tại, hiển thị *"Đang mở dữ liệu của bạn"* và tự khởi động lại vào đúng hồ sơ.

---

## 3. Danh sách API Gateway

- **Base URL:** `<origin của VIETTEL_AI_BASE_URL><VIETTEL_OTP_AUTH_PATH>`
  - Mặc định hiện tại: `https://agent.viettelai.vn/desktop/api/auth`
- **Header chung:** `Accept: application/json`, `Content-Type: application/json` (với `POST`).
- **Timeout:** `15s` (`VIETTEL_AUTH_REQUEST_TIMEOUT_SECONDS`).

| # | Method & Endpoint | Auth | Request (Query / JSON Body) | Response `200` |
|---|---|---|---|---|
| 1 | `POST /phone/send-otp` | Không | `{ "phone": "0912345678" }` | `{ "message": "..." }` |
| 2 | `POST /phone/verify-otp` | Không | `{ "phone": "0912345678", "otp": "123456" }` | `{ "token", "refreshToken", "user" }` |
| 3 | `GET /phone/register/provinces` | Không | — | `[{ "id": "...", "name": "..." }]` |
| 4 | `GET /phone/register/departments` | Không | Query: `?provinceId=<id>` | `[{ "id": "...", "name": "..." }]` |
| 5 | `POST /phone/register/send-otp` | Không | `{ "phone", "fullName"?, "email"?, "provinceId"?, "departmentId"? }` | `{ "message": "..." }` |
| 6 | `POST /phone/register/verify-otp` | Không | `{ "phone", "otp", "fullName"?, "email"?, "provinceId"?, "departmentId"? }` | `{ "token", "refreshToken", "user" }` |
| 7 | `POST /refresh` | Không | `{ "refreshToken": "..." }` | `{ "token", "refreshToken", "user" }` |
| 8 | `POST /logout` | `Bearer <token>` | `{ "refreshToken": "..." }` | `{ "message": "..." }` |

**Lưu ý dữ liệu API:**
- Các trường đăng ký: `fullName` (≤ 100 ký tự), `email` (≤ 200 ký tự); `provinceId` và `departmentId` (≤ 64 ký tự) **chỉ gửi khi có đủ cả hai**.
- `refreshToken` trong phản hồi đăng nhập/refresh: đọc từ JSON `refreshToken`, nếu thiếu sẽ fallback từ header `Set-Cookie: refreshToken=...`.
- Chuẩn hóa đối tượng `user`: dùng `id` hoặc `_id`, lấy SĐT từ `mobile_phone` (fallback số vừa xác minh). Tên/email/username mặc định do gateway tự sinh (`user_<SĐT>`, `email_<SĐT>@...`) được coi là rỗng.

### Ánh xạ mã lỗi Gateway → App

| HTTP Status | Điều kiện | Mã lỗi trong app (`AuthError.code`) | Hành vi UI |
|---|---|---|---|
| `404` | `errorCode === "notRegistered"` | `not_registered` | Tự chuyển sang màn Đăng ký |
| `409` | `errorCode === "alreadyRegistered"` | `already_registered` | Báo số đã đăng ký |
| `400` | Sai định dạng / mã OTP sai hoặc hết hạn | `invalid` (`wrong_code` ở bước verify) | Hiển thị câu lỗi từ máy chủ |
| `401` / `403` | Token/phiên không hợp lệ, bị thu hồi | `rejected` | Xóa phiên, đưa về màn đăng nhập |
| `429` | Vượt giới hạn tần suất | `rate_limited` | Báo đợi vài phút rồi thử lại |
| `5xx` / khác | Lỗi máy chủ | `server` | Báo lỗi máy chủ, thử lại sau |
| Lỗi kết nối / timeout | Không tới được gateway | `network` | Báo lỗi mạng + nút Cài đặt mạng |

### API nội bộ (Electron IPC & Local Server)
- **IPC (`openwork:auth:call` / sự kiện `openwork:auth:changed`):** chỉ mở `state`, `otpSend`, `otpVerify`, `registerOptions`, `logout` (`hubUsage`, `hubKeyInfo` trả `{ status: "not_applicable" }`).
- **Local Server:** `DELETE <localServer>/viettel-ai/account-access` (header `X-OpenWork-Host-Token`) để đồng bộ engine về đường gọi gateway.

---

## 4. Cấu hình `.env` & tệp mã nguồn chính

| Biến môi trường | Mặc định | Tác dụng |
|---|---|---|
| `VIETTEL_AI_BASE_URL` | `https://agent.viettelai.vn/v1` | URL gốc gateway (dùng chung cho mô hình và suy ra origin API đăng nhập) |
| `VIETTEL_AI_BASE_IP` | *(trống)* | IP gọi thẳng gateway khi DNS lỗi (vẫn giữ Host/SNI theo tên miền) |
| `VIETTEL_OTP_AUTH_PATH` | `/desktop/api/auth` | Đường dẫn tiền tố API đăng nhập trên gateway |
| `VIETTEL_OTP_TTL_MINUTES` | `5` | Thời gian đếm ngược hiệu lực OTP trên UI |
| `VIETTEL_OTP_RESEND_SECONDS` | `60` | Thời gian chờ trước khi cho phép gửi lại OTP |
| `VIETTEL_AUTH_REQUEST_TIMEOUT_SECONDS` | `15` | Timeout mỗi lời gọi API đăng nhập |

| Thành phần | Đường dẫn |
|---|---|
| Client & dịch vụ đăng nhập Gateway | `apps/desktop/electron/auth/gateway-auth-service.mjs` |
| Kênh IPC & tệp phiên mã hóa | `apps/desktop/electron/auth/auth-ipc.mjs` |
| Cầu nối loopback gắn Bearer token | `apps/desktop/electron/gateway-pin.mjs` |
| Tách hồ sơ dữ liệu theo SĐT | `apps/desktop/electron/auth/account-profiles.mjs` |
| Giao diện & store màn đăng nhập | `apps/app/src/react-app/viettel/auth/auth-screen.tsx`, `auth-store.ts` |
