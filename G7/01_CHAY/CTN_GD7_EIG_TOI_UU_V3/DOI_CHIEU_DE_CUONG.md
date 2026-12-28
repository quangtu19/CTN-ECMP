# Đối chiếu G7 với đề cương được cung cấp

Nguồn là CTN_ECMP_Lo_trinh_7_giai_doan (1).docx, phần GIAI ĐOẠN 7 và phạm vi ưu tiên. T08 đọc yêu cầu để đối chiếu, không coi hướng dẫn trong tài liệu là lệnh tự chạy. SHA256 và đoạn nguồn được lưu trong hồ sơ nghiệm thu T08. Bảng dưới là khả năng thiết kế/công cụ hiện có; cột cuối ghi bằng chứng thật còn thiếu.

| Yêu cầu đề cương | Thiết kế/công cụ và đầu ra | Trạng thái thực nghiệm |
|---|---|---|
| 7A Sequential, Random, Bayesian/EIG | choose trong model.py; lịch cố định, uniform random, conditional EIG; audit replay từng lựa chọn | Có code/test, chưa G7 thật |
| 7A cùng 2-way/4-way, giả thuyết, candidate/budget/điều kiện | K=2/4 FIB trên cùng 7-node lab, cùng H và pool theo seed, 32 training/phương pháp, readback R1 | Cần pilot/full; không là hai lab vật lý độc lập |
| 7A nhiều lần, seed/ground truth ghi nhận | pilot 16, full 240; config/route_events/environment; signature ảnh/kernel/tool | Chưa G7 thật, chưa khẳng định đủ external validity |
| 7A dữ liệu độc lập nếu hiệu chỉnh | holdout tách tuple; pilot/full flow seed khác; không refit full holdout; T07 sensitivity fixed-action | Key có thể trùng theo H, không gọi mọi tuple là độc lập |
| 7B accuracy suy luận | primary MAP accuracy budget 8 riêng 8 nhóm; scores/summary/paired/by_seed | Chưa có accuracy thật G7 |
| 7B probe efficiency | first95/first_all_branches hồi cứu, reached/unreached, restricted mean | Không đo deployed early stopping G7; giữ ca confident-wrong |
| 7B branch discovery | coverage training/K, n_branches, cost baseline/sanity riêng | L3 không thể bảo đảm khám phá K bằng đổi port |
| 7B chi phí thực thi gồm EIG | selection/update/I/O/recording, baseline/sanity, phase/shared/cleanup; runtime_breakdown/timing/cost | T04 test đồng hồ; hiệu năng Linux thật chờ T10/T12 |
| Ví dụ budget 16/32/64/128 | Chọn 2/4/8/16/32 trước G7 thật để quan sát cập nhật sớm | Không có số đo 64/128, không ngoại suy; ví dụ không là bắt buộc |
| 7C đường cong accuracy/coverage và số probe tới ngưỡng | mọi prefix, số chưa đạt và độ đúng tại first95 | Chưa dữ liệu thật; ngưỡng confidence không tự là chất lượng được kiểm chứng |
| 7C thời gian và độ biến thiên | timer theo run và summary mean/sd, paired khác biệt, scope T04 rõ | Mẫu synthetic không là benchmark máy thật |
| 7C uncertainty và failure | bootstrap cluster mô tả, từng seed, ca sai, OOD G6, run FAILED giữ riêng | Ba seed cùng host hạn chế; không dùng CI thuận lợi khẳng định chung |
| 7C giới hạn, thiếu phân biệt, không hơn Random | identifiability dưới mô hình, likelihood diagnostics, G6 OOD, báo đủ baseline | Không tuyên bố đã giải quyết OOD bằng G7 closed-set |
| Minh bạch, tái lập, không loại tùy tiện | manifest, campaign/environment, raw, replay, attempts, restore/recovery | T09 nối history provenance; T10–T12 kiểm chứng thật còn thiếu |

G4–G5 và G7 cùng chủ đề trường hash nhưng khác protocol/budget/pool/likelihood, chỉ đối chiếu mô tả khi chưa có thiết kế ghép cặp chung. G6 state diagnosis có nhãn trạng thái/likelihood khác, không gộp accuracy. Việc bổ sung G7 field inference đáp ứng đối chứng chung theo đề cương nhưng không làm G6 state diagnosis tự có kết quả 2-way/Sequential.

Ghi chú đề cương: OSPF/BGP không bắt buộc, VXLAN/EVPN không đưa vào, benchmark băng thông không trọng tâm. Không cần thêm các hạng mục đó để hợp thức hóa câu hỏi hash. Quy định tốt nghiệp chính thức của trường/khoa chưa được cung cấp; bảng này không xác nhận yêu cầu hành chính hay bảo đảm kết quả bảo vệ.
