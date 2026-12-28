# G7-T01 — Hợp đồng dữ liệu audit

Bản sửa riêng từ V3, metadata version CTN-G7-3-T01. Chỉ sửa kiểm tra dữ liệu; model.py, backend.py, packet_core.py, topology và cấu hình thí nghiệm giữ nguyên. Không tiếp tục campaign V3 bằng gói này vì code checksum khác. Lab vẫn dùng prefix ctn-g7-v3, không chạy hai phiên bản đồng thời.

## Quy tắc kiểm tra

- audit_schema.py đọc JSON/JSONL nghiêm ngặt: từ chối khóa trùng, NaN, Infinity, -Infinity và số tràn như 1e309, kể cả nằm trong dữ liệu lồng nhau. experiment.load và các lệnh dùng nó cùng áp dụng bộ đọc này.
- Bản ghi packet có đúng 12 trường: seq, phase, mode, step, flow_id, group, sport, dport, egress, ingress, status, packet_elapsed_s. File training thêm baseline_egress, posterior, selection_s, update_s. Trường thiếu hoặc thừa bị từ chối.
- seq/step/flow_id/port phải là số nguyên đúng kiểu; boolean không được xem là 0/1. Port từ 1 đến 65535. Status phải OK, phase/method/group thuộc tập đã khai báo; ingress phải ứng với egress.
- Mọi trường chung giữa journal và từng pha được so sánh chính xác, bao gồm status, group và packet_elapsed_s. Chúng là bản sao từ cùng một phép đo; không có phép tính mới nên không dùng dung sai cho đối soát bản sao.
- Posterior có đúng bốn nhãn, giá trị hữu hạn trong [0,1], tổng bằng 1 với sai số tuyệt đối 1e-12. Replay so từng xác suất với sai số tuyệt đối 1e-11, rel_tol=0.
- Timer packet, selection, update, setup, baseline, initialization, pool preparation, prefix và tổng thành phần phải là số hữu hạn không âm, không chấp nhận boolean/chuỗi. Tổng timer replay dùng sai số tuyệt đối 1e-9 giây, rel_tol=0.
- Histories có đúng ba phương pháp, đúng năm budget 2/4/8/16/32 và đúng trường của mỗi prefix. Pools kiểm tra kiểu và đối chiếu với tập tái tạo từ seed. Metadata kiểm tra các trường cần thiết, config, kiểu synthetic/physical_probes. restored phải là boolean true.
- Metadata/environment/route không áp schema đóng toàn bộ ở T01: metadata có thể có trường chẩn đoán bổ sung; định danh môi trường, thuộc tính route và chính sách campaign thuộc T03/T05. JSON trong các file được audit đọc vẫn phải hợp lệ và hữu hạn.

## Kiểm chứng có thể chạy lại

Chạy bash 00_OFFLINE.sh: 18 test hồi quy cũ và 6 test T01, trong đó một test chứa 34 biến thể dữ liệu lỗi. mutation_check.py có thể xuất kết quả chi tiết:

    python3 -B mutation_check.py --package . --output /tmp/CTN_G7_T01_SYNTHETIC_MUTATIONS_MOI

Chọn đường dẫn output chưa tồn tại. Báo cáo phải có valid_run_pass=true, total_mutations=34, rejected=34, accepted=0. Tất cả là dữ liệu synthetic kiểm thử, không phải packet mạng thật.

## Giới hạn nghiệm thu

T01 kiểm chứng biểu diễn, đối soát và replay dữ liệu. Audit không chứng minh tính xác thực nếu ai đó tạo lại đồng bộ mọi file. Chưa kiểm chứng đồng hồ thực tế, chronology/tổng chi phí T04, ghi probe thất bại T02, khôi phục route đầy đủ T03 hoặc likelihood trên Linux T10/T11. Không thay kết quả G1–G6 và không dùng accuracy cao làm tiêu chí audit.
