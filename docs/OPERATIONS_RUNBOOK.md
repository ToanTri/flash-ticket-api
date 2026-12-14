# Sổ Tay Quy Trình Vận Hành AI & Tự Động Hóa (Operations Runbook)

## 1. Kiến trúc Vận hành AI & Workflow
- **Mô hình NLU nội bộ (`TF-IDF + Calibrated LinearSVC`):** Phân loại 6 ý định nghiệp vụ (`greeting`, `check_inventory`, `auto_quote`, `refund_policy`, `vat_invoice`, `booking_guide`) và bóc tách thực thể số lượng vé, tên sự kiện, hóa đơn VAT.
- **Local RAG (`backend/data/knowledge_base/*.md`):** Truy xuất chính sách chiết khấu, hoàn hủy vé và xuất hóa đơn đỏ kèm trích dẫn nguồn.
- **Grounding PostgreSQL:** Bảng báo giá đối chiếu trực tiếp đơn giá và tồn kho sống tại thời điểm truy vấn.
- **Outbound Webhook (`HMAC-SHA256`):** Bắn sự kiện JSON sang **n8n, Make, Zapier, Google Sheets hoặc Slack/Telegram** khi xuất báo giá (`quote.generated`), thanh toán (`booking.confirmed`) hoặc có câu hỏi mới (`ai.unanswered_logged`).

## 2. Quy trình Vận hành cho Bộ phận Nghiệp vụ
1. **Cập nhật chính sách mới:** Sửa file Markdown trong `backend/data/knowledge_base/` và bấm **`↻ Retrain Model`** trên giao diện Web (hoặc `POST /api/v1/ai/retrain`).
2. **Vòng lặp Active Learning:** Các câu hỏi dưới ngưỡng tự tin `45%` tự động vào hàng đợi `bot_unanswered_logs`. Nhân sự Vận hành AI gán nhãn đúng và bấm **`↻ Retrain Model`**.
3. **Kết nối Workflow:** Nhập URL Webhook của n8n/Make vào Web Console và xác thực header `X-Webhook-Signature` bằng `HMAC-SHA256`.

## 3. Sổ tay Xử lý Sự cố (Incident Playbook)
- **Chatbot độ tự tin thấp:** Gán nhãn tối thiểu 3–5 biến thể câu hỏi tại `/api/v1/ai/unanswered` rồi gọi `POST /api/v1/ai/retrain`.
- **Webhook lỗi `FAILED_EXTERNAL`:** Kiểm tra URL đích tại `/api/v1/ops/webhooks/deliveries` và bấm **Test bắn sự kiện Workflow**.
- **Redis `degraded`:** Chạy `docker restart flash_ticket_redis` (API tự fallback đọc từ PostgreSQL trong lúc gián đoạn).
- **Truy vết request lỗi:** Lấy mã `X-Request-ID` từ Header và chạy `docker logs flash_ticket_api | Select-String "<request_id>"`.
