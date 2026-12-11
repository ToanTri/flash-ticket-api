# Flash-Ticket API — High-Concurrency Event Booking Engine

![CI Status](https://img.shields.io/github/actions/workflow/status/ToanTri/flash-ticket-api/ci.yml?label=CI%20Pipeline&logo=github)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Hệ thống Backend RESTful API xử lý đặt vé sự kiện / săn Flash-Sale với mật độ truy cập đồng thời cao, tập trung giải quyết bài toán **toàn vẹn dữ liệu (ACID)** và **chống bán vượt tồn kho (Race Condition)**.

## Kiến trúc hệ thống (System Architecture)

```mermaid
graph LR
    Client[Client / Concurrent Users] -->|HTTP REST API| API[FastAPI Async Engine]
    API -->|Atomic Conditional Update| DB[(PostgreSQL / SQLite WAL)]
    API -.->|Cache & Rate Limiting Ready| Redis[(Redis 7)]