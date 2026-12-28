# G7-T02 — Nhật ký lần thử và bằng chứng gửi

Bản sửa cộng dồn từ T01, metadata version CTN-G7-3-T02. Không dùng để resume campaign V3/T01. Gói vẫn dùng lab prefix ctn-g7-v3, không chạy đồng thời các phiên bản. model.py và kế hoạch cấu hình, flow seed, budget giữ nguyên.

## Định nghĩa bằng chứng

attempts.jsonl có START trước khi gọi adapter và END trong finally của mỗi probe. START/END ghi seq, phase, mode, step, flow_id, group và port. Mỗi event được flush và fsync trước khi tiếp tục. END có trạng thái gửi, stage, quan sát đầy đủ hoặc một phần, kết quả, loại/thông điệp lỗi, stdout/stderr/returncode bộ gửi khi có và thời gian lần thử. packets.jsonl tiếp tục ghi mọi quan sát adapter trả về, kể cả MISSING/MISMATCH/INACTIVE_BRANCH trước khi dừng; lỗi ném trước trả về được lưu trong attempts.jsonl.

- NOT_SENT: lỗi ở chuẩn bị trước khi bắt đầu gọi lệnh gửi.
- CONFIRMED: nhận token CTN_SENDTO_OK từ tiến trình gửi, in ngay sau khi sendto trả đúng 7 byte. Xác nhận lời gọi gửi vào hệ điều hành, không bảo đảm packet ra dây hoặc đến D. Việc đến D vẫn cần capture khớp.
- UNKNOWN: đã bắt đầu gọi bộ gửi nhưng chưa có token xác nhận. Kể cả timeout/lệnh lỗi, không tự kết luận packet chưa gửi.
- SIMULATED: adapter mô phỏng, không phải packet thật.

Nếu lệnh gửi lỗi nhưng stdout có token, vẫn giữ CONFIRMED cùng lỗi, không retry. Nếu bộ thu lỗi sau gửi, giữ trạng thái CONFIRMED và quan sát từng phần đã thu được. Ngắt SIGINT/SIGTERM được biểu diễn thành KeyboardInterrupt qua cơ chế có sẵn.

## Bộ đếm trong metadata

probe_counts gồm attempted, send_confirmed, not_sent, send_unknown, simulated, valid_observations, failed. attempted là số lần gọi dự định; valid_observations là số quan sát qua kiểm tra packet T01. Các bộ đếm gửi có tổng bằng attempted khi mỗi lần thử có END.

physical_probes trên mạng thật bằng send_confirmed nếu send_unknown=0; nếu còn lần gửi UNKNOWN thì để null. Khi đó send_confirmed là số lần gửi đã xác nhận, không được lấy attempted thay số packet thực tế. physical_probes_basis=SENDTO_ACK ghi rõ cơ sở. Trong mô phỏng, physical_probes giữ số probe mô phỏng để tương thích phân tích, basis=SIMULATED; không được báo số đó là traffic thật.

## Audit và kiểm thử

Run FINISHED T02 bắt buộc có 195 cặp START/END và 195 packet; mọi danh tính/quan sát khớp nhau, mọi END thành công, không UNKNOWN, không lỗi và bộ đếm đúng. Run thật cần token và returncode=0 từ bộ gửi. Run lỗi bị audit từ chối; không có FINISHED; giữ dữ liệu. Bộ đọc vẫn hỗ trợ audit từng run V3/T01 theo schema cũ, nhưng campaign vẫn yêu cầu đúng mã/checksum của chính nó.

Chạy bash 00_OFFLINE.sh: 18 test hồi quy, 6 test T01, 5 test T02. Các test T02 gồm 10 tình huống lỗi qua code Live/Prober với bộ gửi/capture giả, 5 biến thể làm sai nhật ký/bộ đếm, kiểm tra START được lưu trước adapter, không kế thừa bằng chứng lần gửi trước và lỗi giữa training giữ nguyên các lần thử trước.

## Giới hạn

Kiểm thử này không gọi Docker hoặc gửi packet thật. stdout/stderr mô phỏng dùng để kiểm tra phân loại; pilot thật ở T10 phải xác nhận token/capture trên môi trường người dùng. Fsync giảm mất nhật ký, không bảo đảm ghi thành công khi ổ đĩa hỏng/hết chỗ. SIGKILL/mất điện có thể chỉ còn START không END: coi là lần thử chưa kết thúc, trạng thái gửi chưa xác định, không tự chạy lại hoặc chấm điểm. T03 xử lý phục hồi và gián đoạn rộng hơn; T04 phải đánh giá chi phí ghi nhật ký mới. Không thay thuật toán để làm tăng accuracy.
