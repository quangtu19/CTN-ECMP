# Protocol V6.1 — chốt trước chiến dịch mới

## Phạm vi

Nhận diện sau thời điểm thay đổi được điều khiển, trên một router ECMP Linux, có catalog baseline đã đo. Không phải khôi phục hàm hash, tự điều khiển route, phát hiện change-point chưa biết trước, kiểm tra failover vật lý, đo throughput hay chứng minh tổng quát trên ASIC.

Primary: egress log-loss tại budget 8, weighted4 và remove_eth3, báo riêng. So sánh EIG với Random để nối tiếp V5. Round-robin và fixed_schedule là các đối chứng cần trình bày đầy đủ để xác định giá trị của thích ứng. Các budget khác, Brier, state correctness, elapsed time, sensitivity và OOD là phân tích phụ; không chọn lại primary sau khi xem kết quả.

Các CI 95% hiện là khoảng bootstrap mô tả từng phép so sánh, KHÔNG điều chỉnh multiple comparisons. Không dùng việc một trong nhiều CI không chứa 0 làm bằng chứng khẳng định tổng quát. Nếu cần kiểm định xác nhận family-wise, định trước family và bổ sung phương pháp điều chỉnh trước khi thu bộ xác nhận độc lập. Bộ V6 là công cụ thu và phân tích minh bạch, không tự bảo đảm ý nghĩa thống kê hay chất lượng thesis.

## Mô hình

Sáu trạng thái: equal4; weighted4=4:2:1:1; remove từng eth2/3/4/5. Conditional likelihood lấy giao các vùng hash-threshold cũ/mới, epsilon contamination trên 4 egress. Baseline hash giả định đồng đều trong bucket. Priors: uniform hoặc stable (equal4=.5; mỗi trạng thái còn lại=.1). Holdout tuyệt đối không cập nhật posterior hoặc chọn probe.

Không đọc route/state thực tế trong acquisition. Runner biết target để tạo ground truth, nhưng hàm choose chỉ nhận ứng viên, baseline egress, posterior, epsilon, RNG và lịch đã tính trước. State truth chỉ dùng chấm điểm/oracle.

## Đối chứng

Random lấy đều trên tập flow còn lại. Round-robin theo lớp egress, lớp đầu luân phiên theo seed. Fixed_schedule là greedy open-loop Monte Carlo expected IG: 256 particle từ prior, seed mô phỏng cố định 638177, sinh lịch 12 lớp trước khi nhìn dữ liệu. Lịch không thay theo quan sát thực; đây là heuristic gần đúng, không phải nghiệm tối ưu toàn cục. EIG tính IG theo lớp baseline trên posterior hiện tại; tie-break ngẫu nhiên. Không tối ưu từng port chính xác.

Một lớp hết ứng viên: RR/fixed chọn lớp còn lại đầu tiên theo thứ tự vòng từ lớp mong muốn; fallback được replay bởi audit. Cùng pool chưa dùng và holdout. Bốn cyclic orders cân bằng vị trí khi số run chia hết cho 4; n=10 gần cân bằng, không phải counterbalancing toàn bộ carryover. Mỗi phương pháp được reset về baseline và kiểm tra 8 training candidate trước target. Không dùng holdout cho sanity.

## Sampling / inference

Flow seed và hash seed tách biệt. Catalog mới theo flow seed, cùng tuple qua các phương pháp/trạng thái theo kế hoạch. Main: 3 hash seed xác định, 10 flow set mỗi seed mỗi trạng thái. Bootstrap: lấy mẫu hash-seed cluster, rồi lấy mẫu chênh lệch ghép cặp flow set trong cluster. Ba cluster ít: CI chỉ mô tả/exploratory cho thiết kế này, không đại diện toàn bộ host/kernel hoặc tập seed Linux. Tăng số môi trường độc lập hữu ích hơn chỉ tăng rất nhiều flow trên một cấu hình. Kết quả theo từng hash_seed có trong CSV để kiểm tra tính không đồng nhất.

Các prefix phụ thuộc nhau, không coi 4 budget là 4 run độc lập. Oracle cùng likelihood và epsilon, không phải giới hạn Bayes tối ưu cho toàn bộ thông tin gói. Score của oracle theo tập hữu hạn có thể không luôn thấp hơn mọi bộ dự đoán khác.

Không bỏ các run mất gói thực: FAIL và giữ journal. Analyzer từ chối tạo inferential summary nếu campaign thiếu/invalid. Khi rerun phải giữ dữ liệu thất bại ngoài campaign và báo số rerun trong báo cáo. Ghi riêng lý do thất bại; kết quả cuối clean không chứng minh môi trường chưa từng lỗi.

## OOD và độ tin cậy

Calibration 90 run riêng trên sáu trạng thái, không dùng seed test. Mean prequential surprisal tính từ xác suất dự đoán trước từng observation. Ngưỡng empirical95 per method/budget, gộp các hash seed đã chọn; không sử dụng nhãn OOD khi đặt ngưỡng. Đây không phải conformal guarantee vì quan sát thích ứng/phụ thuộc và 3 hash cluster ít.

REJECT_MODEL khi surprisal vượt ngưỡng; nếu không vượt nhưng max posterior<.95 thì ABSTAIN; còn lại IDENTIFY. .95 là threshold posterior, KHÔNG tự bảo đảm accuracy 95%. Negative control độc lập đo false rejection và confident wrong. Các OOD: 3:1:1:1; bỏ eth3+eth4; đổi seed thành seed+1; đảo thứ tự nexthop. OOD vẫn chỉ là vài dạng sai mô hình, không bao phủ mọi mạng lạ.

## Missing-observation campaign

Sau khi packet đã được capture thành công, che một phần observation khỏi thuật toán theo RNG chung giữa phương pháp. Packet gốc vẫn được journal/audit. Budget là probe đã phát; masked không cập nhật posterior. Đây là **mô phỏng thiếu quan sát trên dữ liệu packet thật**, không phải mô phỏng packet loss ở Linux bằng tc, không kiểm thử timeout/retry mạng thực. Không trộn loss này với lỗi capture thật. Chưa triển khai retry tự động để tránh che giấu lỗi và làm sai chi phí.

## Phiên bản và bảo toàn

Mỗi campaign khóa config và checksum code. Output ngoài package, không ghi đè. Khóa toàn cục ngăn các runner V6/setup V6 đồng thời, không ngăn chương trình ngoài V6 tự ý đổi route. SIGINT/SIGTERM được xử lý; mất điện/SIGKILL cần kiểm tra khôi phục. Không giả định tái lập mapping xuyên kernel dù seed giống.

## Nguồn tham khảo (không trực tiếp xác thực code)

- RFC 2992: https://www.rfc-editor.org/rfc/rfc2992
- Linux ECMP sysctls/seed: https://docs.kernel.org/networking/ip-sysctl.html
- Containerlab network: https://containerlab.dev/manual/network/
- Luận án Brice Augustin, Tracing Internet Routes under Load Balancing (LIP6): https://www.lip6.fr/actualite/personnes-fiche.php?LANG=en&ident=D740
- Prediction-Oriented Bayesian Active Learning (AISTATS 2023): https://proceedings.mlr.press/v206/bickfordsmith23a.html
- BayMuDA (SIGCOMM 2025): https://doi.org/10.1145/3718958.3750534

Giữ nguyên mọi kết quả bất lợi. EIG ngang heuristic là phát hiện có giá trị, không phải lý do đổi cách chấm điểm sau khi xem dữ liệu.
