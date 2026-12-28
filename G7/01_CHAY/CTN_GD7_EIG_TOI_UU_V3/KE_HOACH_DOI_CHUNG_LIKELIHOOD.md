# Kế hoạch đối chứng likelihood của G7

So sánh ε = 0,005 với ε = 0,02 bằng dữ liệu mới. Hai cấu hình dùng chung mã V2 và để EIG tự chọn probe theo posterior của mình. Sequential và Random có cùng lịch chọn ở hai cấu hình ε. Mỗi cấu hình chạy đủ ba phương pháp để đối chiếu ánh xạ quan sát và ghi thời gian theo cùng quy trình. Thứ tự hai cấu hình ε đổi luân phiên theo flow seed trong mỗi nhóm K, profile và hash seed.

Bốn giả thuyết và prior đều lấy từ G7 FIX1. Mỗi phương pháp có pool 96 tuple, 32 training probe và 24 holdout tách riêng. Một run có 195 probe kể cả baseline và sanity. Mốc chính là MAP accuracy tại 8 probe, báo riêng tám nhóm K/profile. Các mốc 2, 4, 8, 16 và 32 ghi thêm nhánh quan sát, log-loss, Brier, thời gian và first-hit hồi cứu. Hai cấu hình dùng đúng cùng pool và cùng seed của RNG chọn ứng viên khi hòa.

| Giai đoạn | Hash seed | Flow seed | Số cặp | Số probe kế hoạch |
|---|---|---|---:|---:|
| Pilot kỹ thuật | 12345 | 15001–15002 | 16 | 6.240 |
| Phát triển | 12345, 23456, 34567 | 14001–14010 | 240 | 93.600 |
| Xác nhận | 45678, 56789, 67890, 78901, 89012 | 16001–16010 | 400 | 156.000 |

Số cặp ở tập xác nhận là 50 cho mỗi nhóm K/profile và là lựa chọn thiết kế theo chi phí thực nghiệm. Kết quả theo hash seed và khoảng bootstrap mô tả được báo cùng hiệu ứng ghép cặp. Các seed trên cùng một host/kernel có phạm vi suy rộng giới hạn. Chi phí tính trên cả hai cấu hình ε, chưa tính phép kiểm tra thiết lập lab hoặc các lần bị gián đoạn.

Pilot dùng để kiểm tra capture và tái lập kết quả. Sau pilot, chạy phân tích cặp để kiểm tra chung pool, baseline, sanity, holdout, hai baseline và các tuple EIG quan sát ở cả hai lượt. Bảng `pair_issues.csv` phải trống. Sau tập phát triển, ghi quyết định giữ ứng viên hay dừng, phiên bản mã và tiêu chí diễn giải trước khi thu tập xác nhận. Ưu tiên kiểm tra liệu lợi ích tại 2-way/both có lặp lại ở hash seed mới, đồng thời báo đủ các kết quả còn lại, kể cả chênh lệch bất lợi ở accuracy, coverage và số lần tự tin sai. Nếu số liệu phát triển chưa đủ để giữ ứng viên, kết luận theo mức đó.

## Pilot trên máy có quyền bắt gói

Chạy từ thư mục gói trên Terminal của máy lab. Chọn một thư mục kết quả mới, nằm ngoài thư mục mã. Nếu lab cần thiết lập lại, dùng `setup_lab.sh` trong chính gói này. Kiểm tra cross-user lock bằng tài khoản thường trước khi chạy.

~~~bash
bash 00_OFFLINE.sh
sudo -v
G7_OUTPUT_DIR="$HOME/Downloads/CTN_G7_LIKELIHOOD_V2_REAL"
mkdir "$G7_OUTPUT_DIR"
python3 -B check_sudo_lock.py --output "$G7_OUTPUT_DIR/lock_check.json"
sudo python3 -B g7.py run likelihood-pilot --output "$G7_OUTPUT_DIR/likelihood-pilot"
python3 -B g7.py audit --input "$G7_OUTPUT_DIR/likelihood-pilot" --output "$G7_OUTPUT_DIR/pilot_audit"
python3 -B g7.py analyze --input "$G7_OUTPUT_DIR/likelihood-pilot" --output "$G7_OUTPUT_DIR/pilot_analysis"
~~~

Pilot đạt kỹ thuật khi 32/32 run qua audit, 16 cặp kiểm tra nhất quán, trạng thái là `synthetic=false` và không có lỗi capture hoặc khôi phục. Nếu lỗi, giữ log và điều tra trước khi chạy tiếp. Chạy `run likelihood-dev` hoặc `run likelihood-confirm` với tên thư mục tương ứng cùng cấp với `likelihood-pilot`. Mỗi giai đoạn dùng đường dẫn audit và analysis riêng.

Bảng `summary.csv` có số đo từng phương pháp và từng ε. Bảng `paired_differences.csv` ghi chênh lệch theo từng cặp. Mọi cột `delta_*` bằng giá trị cấu hình A trừ B. `paired_by_hash_seed.csv` và `paired_intervals_descriptive.csv` ghi hiệu ứng theo seed và bất định mô tả. `wrong_prefixes.csv` liệt kê các mốc sai. `design.json` định danh giai đoạn và phân loại dữ liệu thật hay mô phỏng.
