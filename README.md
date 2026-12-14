# Flash-Ticket High-Concurrency Booking API

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Backend hệ thống đặt vé sự kiện chịu tải cao (Flash Sale), chống tranh chấp dữ liệu (**Race Condition / Overselling**), bảo mật xác thực **JWT + RBAC** và tối ưu tốc độ/chống spam bằng **Redis**.

---

## Kiến trúc & Công nghệ
* **Backend:** FastAPI (Python 3.11, Async I/O)
* **Database:** PostgreSQL 16 + Async SQLAlchemy (`asyncpg`)
* **Cache & Rate Limit:** Redis 7 (`redis.asyncio`)
* **Auth & Security:** JWT (`PyJWT`), `bcrypt`, OAuth2 Bearer & RBAC (`ADMIN` / `CUSTOMER`)
* **DevOps & CI/CD:** Docker, Docker Compose, Pytest (`pytest-asyncio`), GitHub Actions

### Sơ đồ kiến trúc tổng quan
```mermaid
flowchart LR
    Client[Client / Load Test] -->|HTTP + Bearer JWT| API[FastAPI Async API]
    API -->|1. Rate Limit 5 req/10s| Redis[(Redis 7)]
    API -->|2. Cache-Aside events:all| Redis
    API -->|3. Atomic Update & ACID| PG[(PostgreSQL 16)]
```

### Luồng xử lý tranh chấp đặt vé đồng thời (Concurrency Sequence)
```mermaid
sequenceDiagram
    autonumber
    actor U1 as User A (Đến trước)
    actor U2 as User B (Cùng thời điểm)
    participant API as FastAPI Server
    participant Redis as Redis (Rate Limit & Cache)
    participant DB as PostgreSQL 16

    U1->>API: POST /api/v1/bookings (qty=1)
    U2->>API: POST /api/v1/bookings (qty=1)
    API->>Redis: INCR ratelimit:booking:user (Ngưỡng 5 req/10s)
    Redis-->>API: OK
    API->>DB: UPDATE events SET available_tickets = available_tickets - 1, version = version + 1 WHERE id = 1 AND available_tickets >= 1
    DB-->>API: rowcount = 1 (Row-Level Lock & trừ vé thành công)
    API->>DB: INSERT INTO bookings (event_id, user_id, quantity)
    API->>Redis: DEL events:all (Xóa cache tồn kho cũ)
    API-->>U1: 201 Created
    API->>DB: UPDATE events ... WHERE id = 1 AND available_tickets >= 1
    DB-->>API: rowcount = 0 (Hết vé)
    API-->>U2: 409 Conflict (Tickets sold out)
```

---

## Điểm nhấn kỹ thuật
1. **Atomic Update & Optimistic Locking:** Trừ vé nguyên tử trực tiếp tại PostgreSQL (`WHERE id = :id AND available_tickets >= :qty`) kèm ràng buộc `CHECK (available_tickets >= 0)`, ngăn chặn hoàn toàn tình trạng bán quá số lượng vé.
2. **JWT Authentication & RBAC:** Mã hóa mật khẩu `bcrypt`, phân quyền `ADMIN` tạo sự kiện (`POST /api/v1/events`) và cô lập lịch sử vé của từng `CUSTOMER` qua khóa ngoại `bookings.user_id`.
3. **Redis Cache-Aside & Rate Limiting:** Cache danh sách sự kiện (`events:all`, `TTL = 60s`), tự động xóa cache khi dữ liệu thay đổi và giới hạn tần suất đặt vé tối đa **5 requests / 10 giây** mỗi tài khoản (`429 Too Many Requests`).

### Thiết kế Cơ sở dữ liệu (ERD) & Phân tích Query
```mermaid
erDiagram
    USERS ||--o{ BOOKINGS : places
    EVENTS ||--o{ BOOKINGS : receives

    USERS {
        int id PK
        varchar email UK
        varchar hashed_password
        varchar role "ADMIN | CUSTOMER"
        timestamptz created_at
    }
    EVENTS {
        int id PK
        varchar title
        int total_tickets
        int available_tickets "CHECK >= 0"
        int price
        int version "Optimistic Lock"
    }
    BOOKINGS {
        int id PK
        int event_id FK
        int user_id FK
        varchar user_email
        int quantity
        varchar status
        timestamptz created_at
    }
```

* **Loại bỏ lỗi Read-Modify-Write:** Thay vì đọc `SELECT available_tickets` lên tầng ứng dụng rồi mới cập nhật (gây âm vé khi nhiều luồng đọc cùng một giá trị tồn kho cũ), hệ thống đẩy điều kiện kiểm tra xuống trực tiếp câu lệnh `UPDATE ... WHERE id = :id AND available_tickets >= :qty`. PostgreSQL tự động áp đặt khóa mức dòng (*Row-Level Lock*) trên sự kiện đó, tuần tự hóa các giao dịch tranh chấp mà không khóa toàn bảng.
* **Chiến lược Indexing:** Đánh Index trên các khóa ngoại `bookings(event_id)` và `bookings(user_id)` để tăng tốc truy vấn lịch sử đặt vé theo từng tài khoản và tổng hợp dữ liệu sự kiện.

---

## Danh sách API Endpoints & Phân quyền

| Nhóm | Method | Endpoint | Quyền truy cập | Mô tả chức năng |
| :--- | :--- | :--- | :--- | :--- |
| **Auth** | `POST` | `/api/v1/auth/register` | Public | Đăng ký tài khoản `CUSTOMER`, băm mật khẩu bằng `bcrypt` |
| **Auth** | `POST` | `/api/v1/auth/login` | Public | Đăng nhập OAuth2 Form và cấp JWT Access Token |
| **Auth** | `GET` | `/api/v1/auth/me` | Bearer Token | Lấy thông tin tài khoản hiện tại từ JWT |
| **Events** | `GET` | `/api/v1/events` | Public | Danh sách sự kiện (đọc từ Redis Cache `events:all`) |
| **Events** | `POST` | `/api/v1/events` | `ADMIN` only | Tạo sự kiện mở bán vé mới và xóa cache cũ |
| **Bookings** | `POST` | `/api/v1/bookings` | Bearer Token | Đặt vé nguyên tử (giới hạn 5 req/10s qua Redis) |
| **Bookings** | `GET` | `/api/v1/bookings` | Bearer Token | `CUSTOMER` xem vé của mình; `ADMIN` xem toàn bộ đơn |
| **System** | `GET` | `/health` | Public | Kiểm tra trạng thái hoạt động của dịch vụ |

---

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

---

## Cấu trúc dự án & Hướng dẫn khởi chạy

```text
flash-ticket-api/
├── .github/workflows/       # GitHub Actions CI tự động chạy Pytest khi tạo PR
├── backend/
│   ├── app/
│   │   ├── api/             # Routers (auth, events, bookings) & JWT Dependencies
│   │   ├── core/            # Cấu hình, Async DB Session, Security (JWT/bcrypt), Redis
│   │   ├── models/          # SQLAlchemy ORM Models (User, Event, Booking)
│   │   ├── schemas/         # Pydantic Request/Response Validation
│   │   ├── services/        # Business Logic (Atomic Booking, Cache-Aside Events)
│   │   └── main.py          # Khởi tạo FastAPI, Lifespan & Seed Admin mặc định
│   ├── scripts/
│   │   └── load_test.py     # Kịch bản Benchmark 100 request đồng thời
│   └── tests/               # Kiểm thử tự động (Auth/RBAC, Concurrency, Redis)
└── docker-compose.yml       # Điều phối 3 container: FastAPI, PostgreSQL 16, Redis 7
```

* **Chạy hệ thống:** `docker compose up --build -d` (Swagger UI: `http://localhost:8000/docs`, Admin mặc định: `admin@flashticket.vn` / `Admin@123`)
* **Chạy kiểm thử tự động:** `docker compose exec -e DATABASE_URL=sqlite+aiosqlite:///./test.db api pytest -v`
* **Chạy Benchmark 100 request:** `docker compose exec api python scripts/load_test.py`

---

## Giải pháp chịu tải & Độ tin cậy cấp Production

Bổ sung các cơ chế xử lý sự cố và chịu tải thực tế trên cụm Docker (**PostgreSQL 16 + Redis 7**):

### 1. Giữ chỗ tạm thời & Tự động nhả vé quá hạn (`Reservation TTL & State Machine`)
* **Bài toán:** Ngăn chặn *"tồn kho ma"* khi người dùng giữ vé nhưng bỏ ngang không thanh toán.
* **Giải pháp:**
  * Đơn đặt vé (`POST /api/v1/bookings`) khởi tạo ở trạng thái `PENDING_PAYMENT` kèm thời hạn `expires_at` (mặc định `300s`) và khóa theo dõi trên Redis (`reservation:booking:{id}`).
  * Xác nhận thanh toán qua `POST /api/v1/bookings/{id}/confirm` cập nhật điều kiện nguyên tử (`WHERE id = :id AND status = 'PENDING_PAYMENT'`) sang `CONFIRMED`.
  * **Background Reaper Worker** chạy ngầm tự động quét đơn quá hạn, chuyển trạng thái sang `EXPIRED`, cộng hoàn vé về PostgreSQL và xóa cache `events:all`.

### 2. Chống đặt trùng đơn khi mạng chập chờn (`Idempotency-Key`)
* **Bài toán:** Tránh tạo trùng nhiều đơn vé khi mạng yếu khiến client gửi lặp lại (retry) cùng một request.
* **Giải pháp:**
  * Hỗ trợ header `Idempotency-Key` kết hợp khóa nguyên tử `SET idempotency:user:{user_id}:{key} ... NX EX 86400` trên Redis và mã băm nội dung `SHA-256`.
  * Khi client retry cùng key và payload, API trả về nguyên vẹn phản hồi JSON cũ mà **không ghi xuống PostgreSQL lần thứ hai**; nếu dùng lại key cho payload khác sẽ chặn ngay với `409 Conflict`.

### 3. Xử lý điểm nghẽn "Hot Row" bằng Redis Lua Script + Redis Streams
* **Bài toán:** Loại bỏ nghẽn cổ chai khóa mức dòng (*Row-Level Lock*) khi hàng nghìn người cùng tranh mua một sự kiện trong cùng một giây.
* **Giải pháp:**
  * Endpoint `POST /api/v1/bookings/fast-track` thực thi **Redis Lua Script** đơn luồng nguyên tử trên RAM (`DECRBY event:{id}:stock`) để kiểm tra và trừ vé trong dưới `1ms`; nếu hết vé lập tức từ chối `409 Conflict` ngay tại tầng RAM.
  * Các đơn giữ vé thành công được đẩy vào hàng đợi bất đồng bộ **Redis Streams** (`XADD bookings:stream`) và trả về `202 Accepted`; **Background Stream Worker** đọc theo lô (`XRANGE` + `XDEL`) để ghi bền vững xuống PostgreSQL, giúp làm phẳng đỉnh tải (*Traffic Shaping*).

---

## Giải pháp AI Operations, Báo giá Tự động & Workflow Automation (v2.2)

### 4. Trợ lý AI Nghiệp vụ nội bộ (Local NLU + RAG) & Báo giá B2B Tự động
* **Mô hình NLU tự huấn luyện (`TF-IDF 1-2 ngram + Calibrated LinearSVC`):** Phân loại 6 nhóm ý định nghiệp vụ (`check_inventory`, `auto_quote`, `refund_policy`, `vat_invoice`, `booking_guide`, `greeting`) và bóc tách thực thể (số lượng vé, tên sự kiện, hóa đơn VAT) trực tiếp trên CPU với độ trễ phản hồi `< 15ms` mà không phụ thuộc API LLM bên ngoài.
* **Local RAG & Live Database Grounding:** Truy xuất quy định từ kho tri thức Markdown (`backend/data/knowledge_base/*.md`) kèm trích dẫn nguồn; đối chiếu trực tiếp đơn giá và tồn kho sống từ **PostgreSQL** để tự động tính chiết khấu bậc thang (5%–20%), cộng thuế VAT 8% và xuất mã báo giá (`QT-...`).
* **Vòng lặp Active Learning (Human-in-the-Loop):** Các câu hỏi có độ tự tin dưới ngưỡng `45%` tự động lưu vào hàng đợi `bot_unanswered_logs` để nhân sự vận hành gán nhãn và tái huấn luyện nóng (`POST /api/v1/ai/retrain`) không gián đoạn dịch vụ.

### 5. Cổng Workflow Outbound Webhook (`HMAC-SHA256`) & Giám sát Vận hành (Observability)
* **Tự động hóa đa nền tảng (n8n / Make / Google Sheets / Telegram):** Bắn sự kiện JSON (`quote.generated`, `booking.confirmed`, `ai.unanswered_logged`) kèm chữ ký xác thực `X-Webhook-Signature: sha256=...` chống giả mạo dữ liệu.
* **Request Tracing & Operations Runbook:** Middleware gắn mã truy vết `X-Request-ID`, đo thời gian xử lý (`X-Process-Time-Ms`), theo dõi sức khỏe PostgreSQL/Redis theo thời gian thực tại `/api/v1/ops/metrics` và tài liệu hóa quy trình xử lý sự cố trong `docs/OPERATIONS_RUNBOOK.md`.