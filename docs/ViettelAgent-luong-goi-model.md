# Luồng gọi Model trên nhánh `main` (OpenWorkVAI)

> Áp dụng cho nhánh `main` (commit `d9d6344e`), chế độ mặc định `VIETTEL_LOGIN=otp-gateway`, gọi lên gateway thượng nguồn `VIETTEL_AI_BASE_URL` (tầng `vlm-gateway-k8s`, vd `https://agent.viettelai.vn/v1`).

---

## Sơ đồ tổng quan

```mermaid
flowchart LR
  UI["UI (Renderer)"] -->|"chat / agent"| Engine["OpenCode Engine<br/>(@ai-sdk/openai-compatible +<br/>OpenWorkGatewayAuth)"]
  UI -->|"hỏi đáp trực tiếp / dịch vụ phụ"| Server["OpenWork Server<br/>(/ai/chat/completions, VLM/OCR, ...)"]
  Engine -->|"HTTP + alias -> real model<br/>+ X-User-Id / X-Trace-Tags<br/>+ Bearer sk-none"| Pin["Cầu nối gateway-pin<br/>(127.0.0.1:&lt;port&gt;/v1<br/>trong Electron Main)"]
  Server -->|"HTTP + real model<br/>+ traceHeaders"| Pin
  Pin -->|"HTTPS (giữ Host &amp; SNI,<br/>tùy chọn nối IP thẳng)<br/>+ Authorization: Bearer &lt;accessToken&gt;"| GW["vlm-gateway-k8s<br/>(VIETTEL_AI_BASE_URL_ORIGIN)"]
  Auth["gateway-auth-service<br/>(Electron Main)"] -.->|"setToken / ensureFresh / 401 refresh"| Pin
  Auth <-->|"OTP / refresh / logout<br/>(ownPath: không gắn token)"| Pin
```

---

## 1. Đăng nhập & vòng đời Token phiên (`otp-gateway`)

- **API đăng nhập** nằm cùng gốc với gateway (`<origin><VIETTEL_OTP_AUTH_PATH>`, mặc định `/desktop/api/auth`), đi qua cầu nối `gateway-pin` nhưng được đánh dấu `ownPath` nên đi nguyên (không chờ làm mới, không tự gắn Bearer token):
  - `POST /phone/send-otp` (hoặc `/phone/register/send-otp`) → gửi mã OTP.
  - `POST /phone/verify-otp` (hoặc `/phone/register/verify-otp`) → trả JWT `token` (access token, TTL mặc định 15 phút), `refreshToken` (trong body JSON hoặc `Set-Cookie: refreshToken=...`) và `user`.
  - `POST /refresh` → cấp cặp token mới; `POST /logout` (gửi kèm `Authorization: Bearer <accessToken>`) → thu hồi phiên trên máy chủ.
- **Cô lập token**:
  - `accessToken` **chỉ nằm trong RAM tiến trình Electron Main** (`gateway-auth-service.mjs`) và được bơm vào cầu nối qua `gatewayPin.setToken(token)`. UI, OpenWork Server và OpenCode Engine **không bao giờ giữ token thật** (chỉ dùng placeholder `apiKey: "sk-none"`).
  - `refreshToken` được mã hóa qua OS keychain (`safeStorage`, fallback `secret.key`) và lưu tại `<userData>/auth/gateway-session.bin` (quyền `0600`).
- **Làm mới tự động**:
  - **Chủ động**: hẹn timer làm mới trước khi hết hạn **60s** (`REFRESH_MARGIN_MS`), đồng thời kiểm tra lại khi máy thức dậy (`powerMonitor.resume` → `wake()`).
  - **Trước khi gọi model**: `ensureFresh()` kiểm tra nếu token còn dưới **10s** (`SEND_MARGIN_MS`) thì chờ làm mới xong (tối đa **15s**) rồi mới chuyển tiếp request.
  - **Khi gateway trả `401`**: `gateway-pin` gọi `tokenRejected()` (chặn dồn lệnh: tối đa 1 lần / **30s**) rồi **gửi lại (replay) đúng 1 lần** với token mới (nếu body ≤ 32 MB). Nếu `/refresh` bị từ chối (`401`/`403`), app xóa phiên và đưa về màn đăng nhập.

> *Ghi chú*: Nhánh `main` cũng đã có sẵn mã hỗ trợ `VIETTEL_LOGIN=cas` (dùng cho nhánh `main-viettel`): dùng chung cơ chế gắn token tại `gateway-pin`, chỉ khác bước đổi vé SSO tại `/sso/exchange`.

---

## 2. Đường gọi Model & gắn Header lên `vlm-gateway-k8s`

1. **Khởi tạo cầu nối (`main.mjs` → `applyGatewayPin`)**:
   - Trước khi khởi chạy OpenWork Server và OpenCode Engine, Electron Main dựng HTTP proxy loopback tại `http://127.0.0.1:<port>`.
   - Ghi đè `process.env.VIETTEL_AI_BASE_URL` thành `http://127.0.0.1:<port>/v1` và lưu địa chỉ thật vào `VIETTEL_AI_BASE_URL_ORIGIN`.
   - Khi app tự mở lại (`relaunch`), `dropPreviousRunEnv` (`inherited-env.mjs`) xóa các biến env do lượt chạy cũ ghi ra để tránh trỏ vào cổng `127.0.0.1` đã đóng.
2. **Tầng OpenCode Engine** *(luồng chat / agent chính)*:
   - Provider `viettel-ai` dùng `@ai-sdk/openai-compatible` với `baseURL = VIETTEL_AI_BASE_URL` (loopback) và `apiKey = "sk-none"`.
   - Plugin `OpenWorkGatewayAuth` (`openwork-gateway-auth.ts`) vá `globalThis.fetch` để chặn mọi request tới `/chat/completions`, `/completions`, `/embeddings`:
     - Lấy cấu hình gateway, alias model và trace headers từ `GET /viettel-ai/gateway` (cache 10s, xác thực nội bộ bằng `X-OpenWork-Host-Token`).
     - `withGatewayKey` / `gatewayRequestBody`: đổi tên model hiển thị sang tên model thật trên gateway, chèn prompt chuẩn nếu là model OCR chuyên dụng (`PaddleOCR` → `"OCR:"`, `mineru` → `"Text Recognition:"`), và giữ `chat_template_kwargs` (`thinking` / `enable_thinking`).
     - Gắn header truy vết Langfuse (khi `VIETTEL_TRACE_TAGS=on`): `X-User-Id: <prefix>_<sđt>_<email>_<họ-tên>` (mặc định prefix `agent_desktop`, bỏ dấu tiếng Việt) và `X-Trace-Tags` (nếu cấu hình).
3. **Tầng OpenWork Server** *(hỏi đáp trực tiếp & dịch vụ phụ)*:
   - `POST /ai/chat/completions` cùng các gọi phụ (VLM/OCR, embedding, rerank, TTS, STT, suggest) gọi trực tiếp tới `gateway.baseUrl` (loopback), mang `traceHeaders` và đi qua `gatewayRequestBody`.
4. **Tầng Cầu nối `gateway-pin.mjs`** *(chốt cuối ra `vlm-gateway-k8s`)*:
   - Giữ nguyên method, path (`/v1/chat/completions`, …), body và các header truy vết (`X-User-Id`, `X-Trace-Tags`, …).
   - **Ghi đè `Authorization: Bearer <accessToken>`** bằng JWT phiên đăng nhập (thay thế `sk-none`/key mặc định).
   - Đặt `Host: <upstream.host>` và chuyển tiếp HTTPS tới `VIETTEL_AI_BASE_URL_ORIGIN`. Nếu `.env` khai báo `VIETTEL_AI_BASE_IP`, mở TCP thẳng tới IP đó nhưng giữ nguyên `Host` và TLS SNI (`servername`) theo hostname thật để qua TLS/Ingress.
   - Timeout ở cầu nối: connect **15s**, idle **10 phút**; nếu người dùng hủy (*Dừng trả lời*), cầu nối đóng ngay socket tới gateway để tránh tốn lượt.

---

## 3. Xử lý phản hồi, Timeout & Ngoại lệ

| Tình huống | Cơ chế xử lý |
| :--- | :--- |
| **Luồng SSE bị treo** | `withStallTimeout` ngắt và cho Engine retry nếu quá **45s** chưa có nội dung thật đầu tiên (`content`, `reasoning`, `tool_calls`) hoặc quá **120s** im lặng giữa luồng. |
| **Ẩn thông tin nội bộ** | `maskGatewayResponse` thay tên model thật và từ khóa hãng (`deepseek`, `qwen`, `vllm`, …) trong lỗi trả về thành `VAI` / tên hiển thị; `hideDefaultGateway` che host gateway gốc. |
| **Hết quota / ngân sách** | `stopRetryOnDailyLimit` đổi lỗi 429 `user_tpd_limit` hoặc `budget_exceeded` thành HTTP **402** kèm thông báo tiếng Việt để Engine dừng retry. |
| **Tràn ngữ cảnh** | Khi nhận `400`/`413`/`422` báo vượt context, plugin gửi mức giới hạn về `POST /viettel-ai/context-limit` để hệ thống tự học cho lượt sau. |
| **Proxy công ty chặn body** | `explainProxyUploadBlock` bắt lỗi `413` từ Squid proxy và đổi thành HTTP **424** để UI báo lỗi mạng nội bộ thay vì hiểu nhầm là tràn ngữ cảnh. |
| **Model người dùng tự thêm** | Gọi thẳng tới `baseUrl` + API key người dùng tự nhập; **không** đi qua `gateway-pin` và **không** gắn token phiên hay `X-User-Id`. |
