# Review file kết quả test + evidence trước khi báo

> **Bắt buộc** (skill `qa` §1 luật 10): mỗi lần chạy xong / sửa xong một file giao (checklist kết quả, RUNLOG,
> REPORT, bảng tổng hợp, file Excel / tài liệu gửi khách) phải review **toàn bộ file + evidence** theo các mục dưới
> đây rồi mới báo xong. Lỗi lặt vặt (sai số đếm, công thức hỏng, chữ lệch, ảnh không khớp) làm người đọc mất niềm tin
> vào cả kết quả test — người dùng không phải người bắt lỗi này. (bài học từ dự án)

> Tự review chưa đủ: người làm dễ bỏ qua lỗi của chính mình, kiểu hay gặp là viết quá điều đã test. Sau khi tự review, gọi
> `qa-deliverable-check` (skill `qa` §5) rồi mới báo. (bài học từ dự án)

## 0. Khi ghi file giao bằng script
1. Chép bản hiện tại ra thư mục tạm trước khi ghi.
2. So giờ sửa của file với lần ghi gần nhất của mình: mới hơn → người dùng đã mở / sửa → hỏi trước khi ghi đè.
   File đang mở bởi chương trình khác → dừng, nhắc người dùng đóng.
3. File có biểu đồ / định dạng mà thư viện ghi làm mất → sửa trực tiếp phần dữ liệu ô (XML) thay vì lưu lại cả file.
4. Ô chữ: xem §2 mục 5 (không bắt đầu bằng `=`).
5. Ghi xong mở lại, đọc lại đúng các ô vừa ghi, rồi review theo §1–§2. (bài học từ dự án)

## 1. Trước khi review — độ phủ đã đủ chưa
- [ ] **Mọi item trong phạm vi có case normal + abnormal** đã chạy thật — ô nhập, ô chọn, nút, phím tắt, tìm kiếm,
      điều kiện lọc / in / xuất, danh sách. Normal: giá trị đúng, biên, trống, ≥ 2 bộ có dữ liệu + 1 bộ không dữ liệu.
      Abnormal: sai định dạng, ký tự lạ (toàn giác, khoảng trắng đầu/cuối, emoji, thẻ HTML, chuỗi kiểu SQL), thiếu một
      nửa điều kiện (chỉ có "từ" hoặc "đến"), giá trị ngoài miền (`checklists/form-input.md`, `checklists/abnormal.md`).
      Kể cả khi đội không viết TC mà chạy theo checklist có sẵn. Ca nào ngoài đặc tả → vẫn theo skill `qa` §1 luật 2.
      Run ghi mức `nhanh` (skill qa luật 10, có DECISIONS): thiếu bộ abnormal mở rộng / ảnh ca không tiêu biểu không tính
      là lệch (ca đó vẫn phải có bằng chứng loại khác — luật 5); phần không bớt vẫn soát đủ.
- [ ] Kết quả ghi trong file nói được cả hai phía: normal ra sao, abnormal ra sao (thông báo lỗi, chặn nhập, cắt
      chữ…) — không chỉ "OK".
- [ ] Mục ghi "không áp dụng" — đối tượng thật sự không có? Có đối tượng mà thiếu dữ liệu → đổi thành BLOCKED / chờ,
      nêu việc cần để kiểm (skill `qa` §1 luật 5).
- [ ] Hành động có nhiều kết quả (nhánh trong code, nhiều lệnh gọi máy chủ) → đã kiểm từng kết quả; chưa kiểm được
      nhánh nào thì nêu trong file kết quả (`bug-patterns.md` mục 26). Đã thêm / sửa / xoá → đã kiểm ở nơi dùng dữ liệu (mục 27).

## 2. Tiêu chí review file
1. **Máy soát trước.** Dự án có script kiểm file (vd lệnh `check`) → chạy, phải sạch. Chưa có mà file giao lặp lại
   nhiều lần → đề xuất viết; mỗi lỗi người dùng bắt được lần đầu → thêm thành luật của script để không lặp lại.
2. **Thông tin đầu file**: người làm, ngày (đúng quy ước của đội: ngày chạy hay ngày kế hoạch), tên file đúng khuôn;
   không còn placeholder / dòng mẫu / tên mẫu ("Tester 1", "〇〇", "TBD").
3. **Số đếm và tổng**: đếm lại từ các dòng chi tiết — số mục, số đã kiểm, số đạt / lỗi, tỉ lệ — khớp ô tổng và khớp
   điều báo trong chat.
4. **Từng câu kết quả** đối chiếu với kết quả thật (log, ảnh, phản hồi): không viết quá điều đã test, nêu rõ tên đối
   tượng khi có ≥ 2, có kết quả normal + abnormal, mã bug / ticket đúng.
5. **Công thức** (file bảng tính):
   - so với file mẫu: mọi ô công thức của mẫu **còn đủ, không đổi**; công thức thêm chỉ khi quy ước của đội cho phép;
   - không ô nào hiện lỗi `#DIV/0!` `#REF!` `#NAME?` `#VALUE!` `#N/A` `#NUM!` (trừ `NA()` cố ý để biểu đồ bỏ trống điểm);
   - ô chữ không bắt đầu bằng `=` (Excel hiểu là công thức → `#NAME?`);
   - **giá trị lưu sẵn** của ô công thức = số tính lại từ dữ liệu (file ghi bằng script thường không được tính lại —
     trình xem không tính lại sẽ hiện số cũ); vùng cộng (SUM, COUNTIF) phủ hết các dòng có dữ liệu;
   - phép chia cho ô có thể bằng 0 trong tình huống thật (vd thực tế chạy sớm hơn kế hoạch → "số kế hoạch" = 0) →
     báo người dùng; công thức của mẫu khách thì **không tự sửa**.
6. **Evidence** — mở **từng** ảnh / file bằng chứng (đúng ảnh đã nhúng trong file giao, không chỉ ảnh tạm):
   **đúng** (khớp mô tả và mục nó làm bằng chứng, đúng bên trước / sau hoặc cũ / mới, đúng màn, đúng dữ liệu),
   **đủ** (mục nào có đối tượng cũng có bằng chứng; thấy được kết quả: thông báo lỗi, giá trị tự hiện, nội dung file
   xuất), **rõ đạt / lỗi** (chỗ cần nhìn được khoanh hoặc nêu trong mô tả, chữ đọc được) — `qa-evidence`.
7. **Trình bày**: phông / cỡ / định dạng ô như mẫu; định dạng số đúng loại (ô giờ / số không mang định dạng ngày);
   khoảng trắng và cách ghi đồng bộ trong file **và giữa các file cùng loại**; chữ không bị cắt (dòng đủ cao —
   Excel tự giãn tối đa 409.5pt, chữ dài hơn phải rút gọn).
8. **Quét ngang**: lỗi tìm thấy ở một file → quét mọi file cùng loại đã làm, sửa cùng một cách.

## 3. Báo
- Báo kết quả review **cùng lúc** với kết quả test: đã soát gì, sửa gì, còn gì chờ người dùng quyết.
- Thiếu một mục ở §1 hoặc §2 → chưa được báo việc đó là xong.

## 4. Review độc lập nhiều vòng
Áp cho vòng review **độc lập** (subagent); người làm tự soát sau mỗi lần sửa vẫn theo skill qa luật 10.
- Trước vòng 1: tự soát theo danh sách lỗi hay gặp (bài học `máy không chặn được`, lệch của các đơn vị trước — `lessons --for
  "review file test"`); chụp có khoanh ngay từ đầu để khỏi chụp lại.
- Vòng sau chỉ soát **phần đã sửa** + phần liên quan; soát lại toàn bộ khi sửa ≥ 5 lệch **hoặc** sửa đụng số đếm / tổng /
  phần dùng chung. Bằng chứng: theo `qa-evidence` §6 (file `xem` liệt kê + file có mô tả vừa đổi).
- Từ vòng 2 chỉ còn lệch chính tả / trình bày / ảnh → sửa xong là đóng, không chạy thêm vòng (sửa câu kết quả, số đếm,
  kết luận → vẫn thêm vòng cho phần đó); ảnh chụp lại người làm vẫn mở xem trước khi đóng.
- Lệch không sửa (không đồng ý) → bảng「Lệch chưa sửa」 kèm lý do, đưa người dùng duyệt.
- Mức chạy `nhanh` (skill qa luật 10) vẫn review; prompt vòng sau nêu số vòng, danh sách đã sửa, sổ xem ảnh riêng của reviewer. (bài học từ dự án)
- Thay đổi công cụ / script / luật (không phải file kết quả test): reviewer đọc **toàn bộ** diff, không bốc mẫu — tìm lỗi
  logic, ca biên, mâu thuẫn với luật cũ, tham chiếu hỏng, test còn thiếu; người làm kiểm lại từng điểm trên code trước khi
  sửa (reviewer có thể nhầm), mỗi lỗi sửa kèm một ca test, chạy lại toàn bộ test. Còn sửa đụng logic → thêm một vòng.
