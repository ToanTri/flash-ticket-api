## Quy định giữ chỗ tạm thời (Reservation TTL)
- Mỗi đơn đặt vé mới được khởi tạo ở trạng thái PENDING_PAYMENT và giữ vé độc quyền trong tối đa 300 giây (5 phút).
- Nếu khách hàng không hoàn tất thanh toán trong thời hạn giữ chỗ, hệ thống Background Worker sẽ tự động chuyển đơn sang EXPIRED và hoàn trả toàn bộ số vé về kho chung.

## Chính sách hoàn hủy và đổi vé
- Yêu cầu hoàn/hủy vé gửi trước thời điểm diễn ra sự kiện tối thiểu 48 giờ: Hoàn 90% giá trị thanh toán (phí xử lý 10%).
- Yêu cầu gửi trong khoảng từ 24 giờ đến dưới 48 giờ trước sự kiện: Hoàn 50% giá trị thanh toán hoặc hỗ trợ chuyển nhượng sang người tham dự khác miễn phí.
- Trong vòng 24 giờ trước giờ khai mạc sự kiện: Hệ thống không hỗ trợ hoàn tiền nhưng vẫn cho phép đổi tên người tham dự tại quầy hỗ trợ.
