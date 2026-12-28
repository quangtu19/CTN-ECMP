# CTN G7 | Bản cuối dùng để chạy và bảo vệ

**Chạy V3 với cấu hình CT10. Dùng Bayes và EIG, ε = 0,02.** Khi trình bày kết quả chính, dùng mốc 8 gói thăm dò. Mỗi phương pháp trong lượt đo đầy đủ vẫn gửi 65 gói, gồm 3 gói cơ sở, 6 kiểm tra, 32 thăm dò và 24 đánh giá. Không đổi ngân sách gốc thành 8 khi muốn tái lập số liệu.

## 1. Xem ngay trên Ubuntu

Sau khi giải nén vào Downloads, mở Terminal và chạy

```bash
cd ~/Downloads/CTN_G7_FINAL
python3 -B chay_g7.py xem
python3 -B chay_g7.py kiem-tra
```

Hai lệnh chỉ đọc tệp, không cần Docker hay sudo. Lệnh thứ hai kiểm tra SHA-256, bản mã và bảng quyết định TN03. Muốn đối chiếu sâu hơn, chạy lệnh sau trên Linux. Chương trình kiểm tra lại 240 lượt FIX1 và 16 cặp CT10. Bước này có thể mất vài phút. Kết quả kiểm tra CT10 được ghi vào thư mục tạm để tránh sửa bằng chứng.

```bash
python3 -B chay_g7.py doi-chieu
```

## 2. Chọn theo mục tiêu

| Mục tiêu | Lựa chọn cho G7 | Căn cứ |
|---|---|---|
| Chạy lab và demo | CTN_GD7_EIG_TOI_UU_V3 + CT10 | Dùng một tiến trình gửi UDP trong mỗi lượt, bắt gói tức thời, gom lệnh Docker, đọc lại cấu hình và chỉ chờ sau khi ghi. |
| Nhận diện cấu hình với 8 gói | EIG | 233/240 đúng (97,08%). Sequential đúng 226 lượt, Random đúng 216 lượt. |
| Dự báo xác suất nhánh với 8 gói | EIG | Log loss 0,621487 và Brier 0,369704, thấp nhất trong ba cách. |
| Nhận diện với đúng 2 gói | Sequential | 168/240 đúng (70%), cao nhất tại mốc này. |
| Mốc nhỏ nhất đã khảo sát đạt 100% | EIG tại 16 gói | 240/240 trên tập đã đo. Ở 32 gói cả ba cùng đạt 100%. Không suy ra bảo đảm cho lần đo mới. |
| Độ phủ trung bình ở 8 gói | Sequential | Sequential và Random cùng 78,65% và cùng 134/240 lượt phủ đủ. Chọn Sequential vì nhận diện đúng hơn Random ở cùng mốc. |
| Độ phủ riêng SPORT, 4 nhánh, 8 gói | Sequential | 85%, cao hơn Random 79,17% và EIG 68,33%. |
| Tham số mô hình | ε = 0,02 | CT08 giữ mức này trên 240 cặp phát triển. Mức 0,005 cải thiện số lượt đúng với BOTH hai nhánh, nhưng làm log loss nhóm này tăng và độ phủ SPORT bốn nhánh giảm. |
| Tốc độ toàn quy trình | CT10 | Trung vị tỷ số trước/sau trên 8 cặp mỗi quy mô là 8,93 lần cho hai nhánh và 8,92 lần cho bốn nhánh. Đầu ra suy luận khớp trong 16 cặp. |
| Điểm chính thức TN01 | FIX1, bảng đã kiểm chứng T12 | 240 điều kiện × 3 cách đo × 5 mốc = 3.600 dòng điểm. Tổng 46.800 gói, không nhân lại theo năm mốc. |

Các hàng theo mục tiêu là cách chọn kết quả để báo cáo. Chương trình không tự chuyển phương pháp giữa các bước. So sánh TN01 tính trung bình đều trên 240 điều kiện, trừ nhóm nêu riêng. Đây là kết quả trong lab Linux ở các seed đã thử. Không chọn phương pháp hay tham số sau khi nhìn nhãn thật của từng lượt.

## 3. Mở tệp nào khi giảng viên hỏi?

Tất cả đường dẫn trong bảng tính từ thư mục 02_KET_QUA.

| Slide | Tệp cuối | Cách đọc |
|---|---|---|
| 10–13 | Trong 03_MINH_CHUNG/FIX1/5b334a6c3854db8fb926 ở thư mục gốc | Mở training_eig.json, tcpdump_r1.log và tcpdump_d.log. Luồng 92 ở bước 4 ra eth4 và tới D qua eth3. |
| 14–15 | tong_hop.csv | 15 hàng, mỗi hàng gồm ngân sách, phương pháp, số đúng, tổng, tỷ lệ đúng, độ phủ, log loss, Brier và số lượt phủ đủ. |
| 15–16 | TN01/scores_replayed.csv | Bảng duy nhất chấm TN01. Lọc budget=8. Với slide 16 lọc thêm k=4 và profile=sport. Xem correct và coverage. |
| 16 | TN01/primary_at8.csv | Mỗi hàng là 30 điều kiện cho một quy mô, một cấu hình và một phương pháp. Hình minh họa tại TN01/accuracy_coverage_4way.png. |
| 17–20 | TN02 thuộc G6 V6.1 | Cần bộ dữ liệu main và ood của G6. Gói G7 không dùng kết quả Pilot hoặc FIX1 để thay cho TN02. |
| 21 | TN03/decision.json và TN03/primary_at8.csv | control là 0,02. candidate là 0,005. Có bảng điểm phát triển và tiêu chí chốt, không kèm nhật ký từng gói của 480 lượt phát triển. |
| 22 | TN04/paired_summary.csv và TN04/audit.json | Lọc metric=measured_run_s. Mỗi lượt gồm 195 gói. Xem từng cặp tại paired_differences.csv. |
| Kiểm chứng | TN01/verification_summary.json và TN01/equivalence_full.json | Tệp đầu kiểm tra dữ liệu gốc. Tệp sau kiểm tra kết quả tính toán của lõi tối ưu trên dữ liệu cũ, không cộng thêm lượt đo. |

**Hai phép đo tốc độ khác nhau.** Thư mục TINH_TOAN chứa phép đo chọn luồng và cập nhật Bayes trên 192 ngữ cảnh cố định. Trong benchmark_fix1_v1_v2.json, dùng các dòng baseline=FIX1 và trường median_speedup. Lõi model.py mang nhãn V2 ở đây trùng SHA-256 với model.py của V3. Hai mức 42,56 và 92,48 lần chỉ áp dụng cho phần tính toán. Slide 22 dùng thời gian toàn lượt CT10, khoảng 8,9 lần.

## 4. Chạy mới trên lab G7 riêng

Cần Linux có Docker, Containerlab, Python 3, nsenter, tcpdump, ip và kernel hỗ trợ các tham số ECMP trong mã. Lab dùng tên ctn-g7-v3. Lệnh thiết lập bên dưới cấu hình lại địa chỉ, tuyến và sysctl trong các node của lab này. Không chạy khi lab đang có phép đo khác. Nếu chỉ xem kết quả đã lưu, dừng ở mục 1.

```bash
cd ~/Downloads/CTN_G7_FINAL
sudo bash 01_CHAY/CTN_GD7_EIG_TOI_UU_V3/setup_lab.sh
sudo python3 -B chay_g7.py demo
```

Demo dùng một lượt tối ưu gồm ba phương pháp, 195 gói. Sau khi đo, chương trình tự kiểm tra và lưu kết quả ở thư mục G7_OUTPUT_demo_* bên cạnh CTN_G7_FINAL. Để đo lại 16 cặp TN04, dùng lệnh riêng sau khi lab sẵn sàng.

```bash
sudo python3 -B chay_g7.py do-cap
```

Lệnh do-cap chạy 32 lượt, 6.240 gói. Mỗi lần tạo một thư mục mới cùng thư mục hậu tố _audit. Cả hai lệnh đo mới đều dùng verify_final.py của CT10. Không dùng chúng để tuyên bố đã chạy lại 240 điều kiện TN01.

## 5. Vì sao còn các tên phiên bản trong thư mục con?

- 01_CHAY có đúng một bộ triển khai V3. CT10 gọi trực tiếp hoặc gián tiếp bốn tệp phụ thuộc từ CT05, CT06, CT07 và CT09. Giữ nguyên tên thư mục để không làm hỏng import và dấu kiểm tra mã. Các bản thử trung gian không được đóng gói riêng.
- 02_KET_QUA là nơi tra kết quả. Bảng TN01 chép từ bản nghiệm thu T12, trùng từng byte với bảng trong hồ sơ bảo vệ. Bảng tổng hợp tính lại từ bảng này. TN03 và TN04 có tập đo riêng.
- 03_MINH_CHUNG giữ dữ liệu thô FIX1, CT10 và bản mã gốc CTN_GD7_DOI_CHUNG_V3_T10_FIX1. Khi chấm lại, FIX1 yêu cầu mã nguồn khớp campaign.json. Các tài liệu lịch sử trong bộ mã thuộc danh sách kiểm tra gốc. Dùng hướng dẫn ở thư mục gốc này để vận hành.
- Gói phát hành dùng bằng chứng đối chiếu lõi từ G7_CAI_TIEN_03 trong kho gốc. Bảng đối chiếu cũ ở hồ sơ bảo vệ dùng mã V1. Mã V3 được kiểm tra theo dấu SHA-256 của chính model.py và model_reference.py.
