# Flash-Ticket High-Concurrency Booking API

Backend hệ thống đặt vé sự kiện chịu tải cao (Flash Sale), chống tranh chấp dữ liệu (**Race Condition / Overselling**), bảo mật xác thực **JWT + RBAC** và tối ưu tốc độ/chống spam bằng **Redis**.

## Kiến trúc & Công nghệ
* **Backend:** FastAPI (Python 3.11, Async I/O)
* **Database:** PostgreSQL 16 + Async SQLAlchemy (`asyncpg`)
* **Cache & Rate Limit:** Redis 7 (`redis.asyncio`)
* **Auth & Security:** JWT (`PyJWT`), `bcrypt`, OAuth2 Bearer & RBAC (`ADMIN` / `CUSTOMER`)
* **DevOps & CI/CD:** Docker, Docker Compose, Pytest (`pytest-asyncio`), GitHub Actions

## Điểm nhấn kỹ thuật
1. **Atomic Update & Optimistic Locking:** Trừ vé nguyên tử trực tiếp tại PostgreSQL (`WHERE id = :id AND available_tickets >= :qty`) kèm ràng buộc `CHECK (available_tickets >= 0)`, ngăn chặn hoàn toàn tình trạng bán quá số lượng vé.
2. **JWT Authentication & RBAC:** Mã hóa mật khẩu `bcrypt`, phân quyền `ADMIN` tạo sự kiện (`POST /api/v1/events`) và cô lập lịch sử vé của từng `CUSTOMER` qua khóa ngoại `bookings.user_id`.
3. **Redis Cache-Aside & Rate Limiting:** Cache danh sách sự kiện (`events:all`, `TTL = 60s`), tự động xóa cache khi dữ liệu thay đổi và giới hạn tần suất đặt vé tối đa **5 requests / 10 giây** mỗi tài khoản (`429 Too Many Requests`).

## Kết quả Benchmark chịu tải thực tế
Kịch bản kiểm thử đồng thời (`backend/scripts/load_test.py`) trên cụm Docker:

| Chỉ số kiểm thử | Giá trị đo được |
| :--- | :--- |
| **Số request đặt vé đồng thời** | `100` requests (từ 100 tài khoản) |
| **Số lượng vé mở bán ban đầu** | `20` vé |
| **Giao dịch thành công (`201 Created`)** | **`20`** |
| **Giao dịch từ chối hết vé (`409 Conflict`)** | **`80`** |
| **Tồn kho còn lại sau kiểm thử** | **`0`** (0% Overselling) |
| **Thời gian xử lý & Thông lượng** | **`0.638s`** (**`156.6 req/s`**) |

## Hướng dẫn khởi chạy
* **Chạy hệ thống:** `docker compose up --build -d` (Swagger UI: `http://localhost:8000/docs`, Admin mặc định: `admin@flashticket.vn` / `Admin@123`)
* **Chạy kiểm thử tự động:** `docker compose exec -e DATABASE_URL=sqlite+aiosqlite:///./test.db api pytest -v`
* **Chạy Benchmark 100 request:** `docker compose exec api python scripts/load_test.py`
