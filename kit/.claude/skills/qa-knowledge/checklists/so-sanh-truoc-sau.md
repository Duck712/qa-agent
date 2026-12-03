# Kiểm thử so sánh trước / sau (bản cũ ↔ bản mới)

> Dùng khi kỳ vọng là "bản mới hoạt động **giống** bản cũ" (nâng cấp hạ tầng / OS / DB / framework, chuyển hệ thống,
> refactor). Bản cũ là oracle. Áp cho mọi loại target, kể cả báo cáo / file xuất. (bài học từ dự án)
> Trích nguồn trong TC: `Nguồn: so-sanh-truoc-sau <số mục>`, vd `so-sanh-truoc-sau 2.1`.

## 1. Chuẩn bị
- [ ] 1.1 Hai bản chạy **cùng điều kiện**: cùng dữ liệu (kiểm hai môi trường đã đồng bộ dữ liệu trước khi so), cùng tài khoản /
  quyền, cùng tham số, gần cùng thời điểm. Ghi version / build của cả hai bên.
- [ ] 1.2 Thao tác **ghi** dữ liệu làm ở cả hai bên, cùng giá trị, tiền tố `QA-`; môi trường dùng chung → skill qa §1 luật 12.
  Thao tác ghi để **cuối** đơn vị việc, sau phần chỉ xem.
- [ ] 1.3 Hỏi người dùng một lần: so những gì (dữ liệu, bố cục, thời gian xử lý, file xuất…), lệch kiểu nào chấp nhận được.

## 2. So gì
- [ ] 2.1 **Toàn bộ dữ liệu hiển thị**: mọi dòng × mọi cột × mọi trang, dòng tổng / số đếm — không so mẫu vài dòng.
- [ ] 2.2 File xuất (PDF / CSV / Excel): nội dung từng trang / dòng, tên file, số trang. Phản hồi API: mã trạng thái + body.
- [ ] 2.3 Thông báo, hộp hỏi, trạng thái nút, thứ tự focus; lỗi hệ thống (HTTP 5xx, lỗi JS, log lỗi máy chủ).
- [ ] 2.4 Dữ liệu nhiều → so bằng script (diff bảng / JSON / text); mắt chỉ xem phần script báo khác và bố cục.

## 3. Kết luận
- [ ] 3.1 **Khác = lỗi (NG)**, kể cả khi đã biết nguyên nhân; nguyên nhân ghi kèm.
- [ ] 3.2 **Chưa chứng minh thì không kết luận "do môi trường / dữ liệu"**. Chứng minh: so toàn bộ để tìm đúng bản ghi lệch,
  kiểm chéo ở màn / API khác, đọc phản hồi máy chủ (người sửa / giờ sửa bản ghi), chạy lại ≥ 2 lần. Đã rõ nguyên nhân
  (thao tác tay, dữ liệu môi trường) → hỏi người dùng cách ghi, ghi DECISIONS, áp chung cho các lần sau.
- [ ] 3.3 **Giống nhau vẫn có thể là lỗi**: lỗi hệ thống ở cả hai bản (5xx, lỗi JS, hộp không đóng, nhiều hộp chồng nhau) vẫn ghi.
- [ ] 3.4 Hành vi đáng ngờ nhưng giống nhau, không phải lỗi hệ thống → không phải lệch do nâng cấp; cách ghi (OK / ghi chú /
  hỏi khách) hỏi người dùng **một lần**, ghi DECISIONS, rồi áp chung.

## 4. Lệch giả hay gặp → cách tránh
| Mục | Lệch giả | Cách tránh |
|---|---|---|
| 4.1 | Gõ ngay khi ô vừa nhận focus, ô tự định dạng lại → mất ký tự đầu | Chờ ô sẵn sàng rồi mới gõ; gõ từng ký tự; chờ thông báo / tên tự hiện xong mới đọc |
| 4.2 | Locale / ngôn ngữ / múi giờ máy chủ khác nhau | Kiểm trước khi so (định dạng ngày, thứ, số); khác thì báo người dùng, không so tiếp |
| 4.3 | Dữ liệu đổi giữa hai lần xem (người khác / job đang chạy) | So gần cùng thời điểm; đọc giờ sửa bản ghi; chạy lại |
| 4.4 | Thứ tự không ổn định khi khoá sắp xếp trùng | So theo khoá, không theo vị trí dòng |
| 4.5 | Số tự tăng, dấu thời gian, mã phiên | Loại khỏi phép so, ghi rõ đã loại gì |
| 4.6 | Cache / phiên cũ | Tải lại / đăng nhập lại trước mỗi bộ so |

## 5. Bằng chứng
- [ ] 5.1 Cặp cũ / mới **cùng bước**, thấy được địa chỉ (URL / host) để phân biệt hai bên; chụp ca tiêu biểu theo quy ước của dự án;
  lệch thì luôn chụp cả hai bên và khoanh chỗ lệch.
