## Hướng dẫn đặt vé tiêu chuẩn và đặt vé siêu tốc Fast-Track
- Luồng tiêu chuẩn (POST /api/v1/bookings): Khóa dòng nguyên tử trên PostgreSQL, phù hợp đặt vé thông thường và hỗ trợ Idempotency-Key chống trùng đơn khi mạng yếu.
- Luồng siêu tốc Fast-Track (POST /api/v1/bookings/fast-track): Trừ tồn kho tức thì trên RAM thông qua Redis Lua Script và đẩy đơn qua Redis Streams, tối ưu cho thời điểm mở bán Flash Sale hàng nghìn lượt truy cập cùng lúc.
- Sau khi bấm Thanh toán ngay (Confirm), đơn chuyển sang CONFIRMED và mã vé điện tử QR được kích hoạt để quét tại cổng check-in trước giờ sự kiện 60 phút.
