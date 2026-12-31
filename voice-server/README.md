# Máy chủ giọng nói tiếng Việt

Đọc bằng VieNeu-TTS v3 Turbo, nghe bằng Zipformer tiếng Việt. Chạy trên CPU, ngay tại máy, qua các đường dẫn `/v1/audio/*` giống API của OpenAI.

## Chạy

```bash
cd voice-server && uv run python server.py
```

Lần đầu tải khoảng 350 MB mô hình từ Hugging Face. Máy chủ dùng khoảng 1 GB RAM và phải đang chạy thì voice mode, nút đọc to và nút đọc chính tả mới hoạt động.

## Nối với Open WebUI

Mở **Cài đặt**, trong nhóm **Năng lực** chọn **Âm thanh** (hoặc thêm `/?settings=admin:audio` vào địa chỉ), rồi đặt cả hai phần thành **OpenAI**:

|         | Chuyển giọng nói thành văn bản | Chuyển văn bản thành giọng nói |
| ------- | ------------------------------ | ------------------------------ |
| URL     | `http://127.0.0.1:8020/v1`     | `http://127.0.0.1:8020/v1`     |
| Khoá    | bất kỳ, hoặc `VOICE_API_KEY`   | bất kỳ, hoặc `VOICE_API_KEY`   |
| Mô hình | `zipformer-vi`                 | `vieneu-v3-turbo`              |
| Giọng   |                                | `Trúc Ly`                      |

Nếu Open WebUI chạy trong Docker, đặt `HOST=0.0.0.0` cùng `VOICE_API_KEY`, rồi dùng `http://host.docker.internal:8020/v1`.

## Biến môi trường

| Biến                  | Mặc định                                 | Ý nghĩa                                   |
| --------------------- | ---------------------------------------- | ----------------------------------------- |
| `HOST`, `PORT`        | `127.0.0.1`, `8020`                      | Địa chỉ lắng nghe                         |
| `VOICE_API_KEY`       | trống                                    | Khoá mà bên gọi phải gửi                  |
| `VOICE_TTS_DEFAULT`   | `Trúc Ly`                                | Giọng dùng khi tên giọng không tồn tại    |
| `VOICE_TTS_THREADS`   | `4`                                      | Số luồng đọc; nhiều hơn không nhanh hơn   |
| `VOICE_TTS_STREAMS`   | `2` (int8), `1` (fp32)                   | Số câu đọc cùng lúc, câu sau xếp hàng     |
| `VOICE_TTS_PRECISION` | `int8` nếu CPU có VNNI, không thì `fp32` | int8 trên CPU không có VNNI cho tiếng méo |
| `VOICE_STT_THREADS`   | `4`                                      | Số luồng nghe                             |

## Giới hạn

Bản chép lời không có dấu câu, và từ tiếng Anh hay thuật ngữ kỹ thuật thường bị nghe sai.

## Kiểm thử

```bash
uv run --group dev pytest
```
