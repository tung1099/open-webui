# Nguyễn An
Backend Developer

## Liên hệ
Hà Nội, Việt Nam
an@example.com

## Kỹ năng
### Backend
Java, Spring Boot, REST API
### Dữ liệu
PostgreSQL, Redis
### Kiểm thử
JUnit, Testcontainers
### Công cụ
Git, Docker, GitLab CI

## Học vấn
### Đại học Bách khoa Hà Nội
Kỹ sư Công nghệ thông tin
2018 – 2022

## Ngoại ngữ
### Tiếng Anh
Đọc tài liệu kỹ thuật và viết tài liệu API.

## Hồ sơ
Lập trình viên backend với 3 năm phát triển API cho hệ thống bán hàng. Tập trung vào hai vấn đề của quy trình đặt hàng: ngăn đơn trùng khi khách gửi lại yêu cầu và giữ dữ liệu tồn kho nhất quán khi nhiều người cùng mua.

## Kinh nghiệm
### Backend Developer — ABC Technology
> 01/2023 – 12/2025
- Phát triển API tạo, tra cứu và hủy đơn bằng Java và Spring Boot. Thống nhất mã lỗi với nhóm ứng dụng để khách biết khi nào có thể thử lại.
- Phân tích truy vấn lịch sử đơn bằng EXPLAIN ANALYZE. Bổ sung chỉ mục theo khách hàng và thời gian tạo, giảm độ trễ p95 từ 820 ms xuống 310 ms trên cùng bộ dữ liệu thử nghiệm.
- Viết kiểm thử tích hợp bằng JUnit và Testcontainers. Đưa các ca hủy đơn, hoàn tồn và gửi lại yêu cầu vào GitLab CI để kiểm tra trước khi hợp nhất mã.

## Dự án tiêu biểu
### Xử lý đơn hàng khi kết nối gián đoạn
> Spring Boot, PostgreSQL
Khi mạng chập chờn, ứng dụng có thể gửi lại yêu cầu tạo đơn sau khi máy chủ đã ghi dữ liệu.
- Gắn mã định danh cho mỗi yêu cầu và đặt ràng buộc duy nhất trong PostgreSQL. Khi nhận lại cùng mã, API trả về đơn đã tạo.
- Kiểm thử bằng cách gửi đồng thời 20 yêu cầu cùng mã. Hệ thống chỉ ghi một đơn và trừ tồn kho một lần.
### Đối soát tồn kho cuối ngày
> Java, PostgreSQL, Redis
- Xây dựng tác vụ so sánh số lượng giữ chỗ với các đơn đang mở. Tổng hợp chênh lệch theo mã sản phẩm để nhân viên kho xử lý đúng nhóm đơn.
- Tách dữ liệu hiển thị trong Redis khỏi số liệu đối soát trong PostgreSQL, tránh báo sai khi bộ nhớ đệm chưa cập nhật.
