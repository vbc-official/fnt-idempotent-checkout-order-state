---
name: fnt-idempotent-checkout-order-state
description: >-
  Kích hoạt khi: Người dùng bấm nút 'Đặt hàng' nhiều lần liên tiếp khi mạng 4G chậm làm hệ thống tạo ra 2-3 đơn hàng giống hệt nhau. Thiết kế máy trạng thái đơn hàng (Order State Machine) chặt chẽ tránh chuyển trạng thái sai quy trình, kết hợp cơ chế Idempotency-Key từ client/API gateway để chống tạo đơn trùng và trừ tiền 2 lần khi người dùng bấm đúp hoặc mạng chập chờn. Đầu ra: Tài liệu và code OrderStateMachine với đầy đủ ma trận chuyển đổi hợp lệ.
---

# Thiết kế máy trạng thái đơn hàng và chống tạo đơn trùng (Idempotency Key)

> **Nhóm chuyên môn:** Tích hợp Web/App & Fintech Việt Nam | **Repository:** `vbc-official/fnt-idempotent-checkout-order-state`

## 1. Khi nào kích hoạt
- Người dùng bấm nút 'Đặt hàng' nhiều lần liên tiếp khi mạng 4G chậm làm hệ thống tạo ra 2-3 đơn hàng giống hệt nhau.
- Hệ thống có nhiều luồng cập nhật trạng thái đơn hàng song song (khách hủy đơn đúng lúc kho đang xác nhận đóng gói hoặc webhook thanh toán đến muộn).
- Cần chuẩn hóa kiến trúc backend cho quy trình Checkout chịu tải cao và an toàn dữ liệu.

## 2. Căn cứ pháp lý & Chuẩn nghiệp vụ
- Đặc tả HTTP Idempotency-Key Header (IETF draft-ietf-httpapi-idempotency-key-header).
- Lý thuyết Máy trạng thái hữu hạn (Finite State Machine - FSM) với bảng chuyển đổi trạng thái hợp lệ (Allowed Transitions Matrix).
- Kiểm soát đồng thời lạc quan (Optimistic Concurrency Control dùng cột `version`) và khóa bi quan (`SELECT FOR UPDATE`).

## 3. Dữ liệu đầu vào cần thu thập
| Thông tin cần có | Mô tả & Yêu cầu cụ thể |
| :--- | :--- |
| **Sơ đồ trạng thái đơn hàng (Order States)** | Danh sách đầy đủ trạng thái: DRAFT, PENDING_PAYMENT, PAID, CONFIRMED, PACKING, SHIPPING, DELIVERED, COMPLETED, CANCELLED, REFUNDED. |
| **Ma trận chuyển đổi hợp lệ** | Quy định rõ từ trạng thái A được phép chuyển sang các trạng thái B nào và bởi tác nhân nào (User, Admin, Webhook, Cron). |
| **Cơ chế lưu Idempotency Key** | Redis hoặc bảng `idempotency_keys` lưu key, request_hash, trạng thái đang xử lý (LOCKED) và response đã lưu. |
| **Chính sách hoàn trả tài nguyên khi hủy** | Quy tắc nhả tồn kho (release stock), hoàn voucher và hoàn tiền ví khi đơn chuyển sang CANCELLED. |

## 4. Quy trình thực hiện từng bước
### Bước 1: Định nghĩa Ma trận chuyển đổi trạng thái (Order FSM)
  - Liệt kê bảng chuyển đổi hợp lệ dạng Map<CurrentState, AllowedNextStates[]>; mọi yêu cầu chuyển trạng thái không nằm trong bảng phải bị từ chối với lỗi HTTP 409 Conflict.
  - Tách riêng trạng thái thanh toán (payment_status) và trạng thái giao vận (fulfillment_status) hoặc định nghĩa rõ mối liên hệ giữa chúng.

### Bước 2: Triển khai Middleware Idempotency-Key cho API tạo đơn
  - Yêu cầu Frontend sinh UUID v4 cho mỗi phiên checkout và gửi qua header `Idempotency-Key`; nếu người dùng bấm lại khi mạng lỗi thì giữ nguyên key đó.
  - Tại Backend, dùng `SET key 'PROCESSING' NX EX 30` (Redis) hoặc INSERT UNIQUE vào DB: nếu đang PROCESSING thì trả HTTP 409/429; nếu đã COMPLETED thì trả lại đúng response JSON cũ mà không tạo đơn mới.

### Bước 3: Kiểm tra Request Fingerprint tránh dùng nhầm Key
  - Tính hash SHA-256 của payload giỏ hàng/đặt đơn đi kèm `Idempotency-Key`.
  - Nếu cùng một `Idempotency-Key` nhưng payload khác nhau (user sửa giỏ hàng nhưng client quên đổi key), trả về lỗi 422 Unprocessable Entity.

### Bước 4: Cập nhật trạng thái an toàn với Atomic Condition / Optimistic Lock
  - Mọi câu lệnh UPDATE trạng thái đơn hàng phải kèm điều kiện trạng thái cũ và tăng version: `UPDATE orders SET status = :next, version = version + 1 WHERE id = :id AND status = :expected_current AND version = :expected_version`.
  - Nếu số dòng bị ảnh hưởng (affected rows) === 0, rollback transaction ngay lập tức để ngăn 2 luồng xung đột (ví dụ vừa hủy đơn vừa giao hàng).

### Bước 5: Ghi lịch sử chuyển trạng thái và giải phóng tài nguyên
  - Mỗi lần chuyển trạng thái thành công, ghi 1 bản ghi vào `order_state_logs` (from_status, to_status, actor_type, actor_id, reason, created_at).
  - Khi chuyển sang CANCELLED/EXPIRED, chạy logic hoàn tồn kho và hoàn lượt sử dụng voucher trong cùng transaction.

## 5. Công thức & Quy tắc kiểm soát
- Idempotency Key TTL tối thiểu = 24 giờ để bao phủ các lần retry từ mobile app hoặc webhook.
- Quy tắc cập nhật trạng thái: `affected_rows === 1` mới được coi là chuyển trạng thái thành công; nếu 0 phải ném ConcurrentModificationError.
- Không bao giờ cho phép chuyển từ trạng thái kết thúc (COMPLETED, CANCELLED, REFUNDED) ngược về trạng thái đang xử lý.

## 6. Lỗi thường gặp & Checklist nghiệm thu
### Lỗi thực tế cần tránh
- [!] Dùng debounce ở nút bấm Frontend làm giải pháp duy nhất; khi mạng chập chờn hoặc user mở 2 tab, backend vẫn bị tạo 2 đơn.
- [!] Không lưu response cũ cho Idempotency-Key mà trả lỗi 409 khiến app client tưởng đặt hàng thất bại dù đơn đầu đã thành công.
- [!] Kiểm tra trạng thái trong code (`if (order.status === 'PENDING')`) rồi mới UPDATE mà không có `WHERE status = 'PENDING'` hay `FOR UPDATE`, dẫn đến race condition.

### Checklist đầu ra bắt buộc
- [ ] Tài liệu và code OrderStateMachine với đầy đủ ma trận chuyển đổi hợp lệ.
- [ ] Idempotency Middleware (Redis/Postgres) kiểm tra key, request hash và cache response.
- [ ] Cập nhật DB theo cơ chế Optimistic Lock (`version`) + bảng `order_state_logs`.
- [ ] Integration test mô phỏng 2 luồng xung đột: khách bấm hủy đơn đồng thời với admin xác nhận đơn.
