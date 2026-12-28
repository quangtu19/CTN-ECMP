# Protocol G7 hiện hành của gói T08

Đây là protocol thống nhất cho bản cộng dồn T01–T08. README.md hướng dẫn chạy; CO_SO_LY_THUYET_VA_KIEM_CHUNG.md mô tả mô hình hiện hành; DOI_CHIEU_DE_CUONG.md nối yêu cầu với bằng chứng. Các file THAY_DOI_* chỉ ghi lịch sử. Metadata measurement giữ schema CTN-G7-3-T04; phiên bản gói được nhận dạng bằng MANIFEST.json và campaign.code, không suy ra từ riêng metadata.version.

## Câu hỏi và mốc phát triển

Trong Linux IPv4 UDP ECMP có IP/protocol cố định và tập trường hash thuộc bốn cấu hình khai báo, EIG cải thiện suy luận trường hash, dự đoán egress, coverage và chi phí bao nhiêu so với Sequential và Random cùng điều kiện?

G7 được thiết kế sau khi đã xem G1–G6 và các thất bại OOD. Protocol này chỉ khóa trước phép đo G7 thật. G4–G5 là lịch sử suy luận trường hash; G6 là chẩn đoán trạng thái forwarding sau thay đổi với likelihood khác. Không gộp accuracy hay ghép cặp trực tiếp hai bài toán. Giữ cả kết quả EIG không hơn đối chứng và các run kỹ thuật hợp lệ nhưng suy luận sai.

## Ma trận và phép đo

Một lab ctn-g7-v3 có 7 node, 9 link data-plane, cùng kernel host. K=2 dùng eth2/eth3; K=4 dùng eth2/eth3/eth4/eth5, trọng số 1. Đây là hai trạng thái FIB trên cùng lab bốn nhánh, không phải hai mạng vật lý độc lập. Static ECMP đủ cho mục tiêu hash; không đo hội tụ OSPF/BGP, throughput hoặc số đường Internet tổng quát.

IPv4 UDP từ 10.0.1.2 đến 10.0.99.2. Custom policy 3 và mask l3=7, sport=23, dport=39, both=55 được đọc lại ở R1. H_L3/H_SPORT/H_DPORT/H_BOTH chỉ phân biệt vai trò port khi IP/protocol cố định. Không suy được riêng bit IP/protocol nào ảnh hưởng hash nếu không thay chúng. H_L3 là nhãn quy ước cho profile 7; kết quả policy 0/1 cũ được trình bày riêng.

Mỗi flow seed tạo pool 96 tuple UDP, 32 mỗi nhóm sport/dport/both, và holdout 24 tuple, 8 mỗi nhóm, disjoint tuple với pool. Chia holdout trước quan sát, không dùng cho chọn action/update/hiệu chỉnh. Unique 5-tuple không đồng nghĩa unique effective key theo mỗi giả thuyết. Không giả định packet byte-identical vì socket UDP tạo checksum/IP ID bình thường.

Sequential luân phiên sport/dport/both; mỗi nhóm chọn tuple chưa dùng nhỏ nhất theo sport,dport. Random lấy đều flow chưa dùng trong cùng pool. EIG tính mutual information từng flow theo history hiện tại; RNG tie-break gain trong 1e-11 của max. choose không nhận nhãn thật/sysctl, chỉ nhận posterior, history, candidate, nhánh baseline, tập interface và RNG. Ground truth dùng cấu hình/validation/chấm điểm.

Ba baseline lặp để validation, đúng một observation baseline vào inference. Sáu sanity không cập nhật posterior. Mỗi phương pháp đo 32 training + 24 holdout; holdout từng marginal chỉ dùng history training, không update bằng các outcome holdout khác. Prior H đều, epsilon=.02 primary; likelihood latent theo key mô tả trong tài liệu lý thuyết.

| Campaign | K | Profile | Hash seed | Flow seed | Đơn vị ghép cặp | Probe kế hoạch |
|---|---|---|---|---|---|---|
| pilot | 2,4 | 4 profile | 12345 | 12001–12002 | 16 | 3120 |
| full | 2,4 | 4 profile | 12345,23456,34567 | 13001–13010 | 240 | 46800 |

Mỗi đơn vị gồm ba phương pháp, 65 probe/phương pháp = 3 baseline + 6 sanity + 32 training + 24 holdout, tổng 195. Không gộp pilot vào full. Pool ghép theo flow seed giữa K/profile/hash seed không tạo mẫu môi trường độc lập. Sáu hoán vị thứ tự phương pháp luân phiên theo seed; 10 flow seed chỉ gần cân bằng, chưa loại carryover. Không thay seed theo việc EIG thắng/thua.

## Chỉ số đã khóa

METRICS_LOCK.json khóa primary: state MAP accuracy tại budget 8, báo riêng đủ 8 nhóm K/profile, so với cả Sequential và Random. Báo mọi prefix 2,4,8,16,32. Đề cương nêu 16/32/64/128 như ví dụ; prefix nhỏ giúp quan sát cập nhật sớm. Không có dữ liệu 64/128, không ngoại suy đường cong tới đó. Không chọn lại primary sau dữ liệu mới.

Exact MAP hòa theo thứ tự HYPOTHESES cố định, không phụ thuộc thứ tự dictionary. Near-tie tuyệt đối 1e-12 được ghi map_tie_count/tie_fractional_accuracy như chẩn đoán nhạy, không thay exact argmax. Posterior .95 là độ tập trung mô hình, không bảo đảm accuracy .95.

Secondary: log-loss categorical (ln), Brier, egress top1, entropy, coverage training, first-hit và timer. Coverage chia nhánh training đã thấy cho K cấu hình. L3 không bảo đảm khám phá K bằng đổi port; không coi đó là lỗi kỹ thuật. K biết từ lab, không được suy như số đường mạng chưa biết. Báo chi phí baseline/sanity riêng dù coverage chính chỉ tính training.

First95/first_all_branches là hồi cứu từ fixed32. Run chưa đạt góp horizon B vào restricted mean E[min(T,B)]; báo cả tỷ lệ đạt/không đạt và confident-wrong. Không dùng reached-only mean để tuyên bố tiết kiệm. G7 chưa triển khai dừng sớm thật; G6 Adaptive được báo riêng theo thiết kế của nó.

## Timer và thống kê

training_elapsed_s đo từ đầu training qua checkpoint của chính bước B: chọn, I/O adapter, update, validation, journal/fsync và ghi dữ liệu. algorithm_total_s = selection_total_s + update_total_s. recording_total_s và training_other_s tách phần ghi/phần còn lại. baseline_s chỉ 3 baseline; sanity_s riêng 6 sanity; holdout_s tách riêng. measured_run_s từ đầu run qua cleanup, loại ghi timing/metadata cuối, audit và analyze. setup_lab.sh cũng ngoài phạm vi. Xem THAY_DOI_T04.md và timing.json; timer cũ có định nghĩa khác. Không gọi adapter time là RTT, độ trễ truyền thuần hoặc CPU time.

Cha đã gồm con: không cộng các tổng lồng nhau hoặc tính shared setup cho mỗi phương pháp/prefix. Prefix B giả định 9+B probe trước holdout, 33+B nếu cộng 24 holdout đánh giá; mỗi đơn vị thực tế vẫn đo đủ 195. Ping/setup/run lỗi/chạy lại nằm ngoài số acquisition kế hoạch, phải báo thêm.

So sánh baseline trừ EIG ghép K/profile/hash seed/flow seed/budget. Bootstrap 2500 lần theo hash-seed cluster rồi flow set là mô tả. Chỉ ba hash seed trên cùng host/kernel, không tương đương nhiều nền tảng. Packet, phương pháp trong cùng đơn vị và prefix không phải mẫu độc lập. CI chưa điều chỉnh nhiều phép so sánh; không chọn một CI thuận lợi để tuyên bố ưu thế phổ quát. Accuracy 30/30 là kết quả mẫu, không bảo đảm dân số 100%.

## Nghiệm thu và lỗi

Verify mã, lấy khóa trước tạo campaign, đối chiếu kernel/Python/image/tool. Full chỉ sau pilot đủ cùng gói/kiểu dữ liệu/môi trường. Không sửa mã khi chạy, không sửa campaign.json để lách kiểm tra. Thay môi trường/mô hình cần phiên/pilot phù hợp.

Readback route/policy/fields/seed trước/sau mỗi phương pháp; baseline/sanity/holdout phải ổn định giữa phương pháp. Raw R1/D phải khớp thứ tự/tuple/nhánh/count/footer, zero kernel drop. Replay selection/posterior và kiểm tra timer. Readback hai đầu không chứng minh không có drift thoáng qua; giữ capture và hạn chế tiến trình ngoài thay lab.

attempts.jsonl giữ START/END, lỗi và trạng thái CONFIRMED/NOT_SENT/UNKNOWN/SIMULATED. CONFIRMED chỉ xác nhận sendto đủ byte, không xác nhận đến D. Run lỗi không FINISHED, không xóa/retry tự động. Resume chỉ skip run đúng mã/config đã audit; run dở làm dừng. Nếu quyết định chạy lại, giữ folder cũ ngoài campaign và ghi lý do/lần chạy lại; không loại vì accuracy thấp.

Snapshot trước capture, route supported được kiểm tra trước đo. Cleanup thử độc lập từng bước và readback, lưu báo cáo dù thất bại. SIGINT/SIGTERM kích hoạt cleanup; SIGKILL/mất điện có thể bỏ qua finally. Xem PHUC_HOI_SAU_GIAN_DOAN.md. Khóa chỉ bảo vệ tiến trình dùng cùng khóa.

YAML dùng network-multitool:latest chưa ghim digest sẵn; run ghi image ID và chặn thay image trong campaign. Tái lập sang máy khác cần ghim image thực tế; tag latest không bảo đảm rebuild bit-for-bit. Simulator SHA256 chỉ kiểm tra phần mềm, không chứng minh Linux hash và không tạo packet thật.

## Kiểm tra mô hình và giới hạn kết luận

Kế hoạch T07 tại KE_HOACH_KIEM_CHUNG_MO_HINH.md định trước epsilon .005/.02/.05/.1 và ba prior, không refit full holdout. sensitivity.py là FIXED_ACTION_REPLAY, không đánh giá reselected EIG. likelihood_observations/check/summary chẩn đoán dưới known truth; ổn định key, phân bố và phụ thuộc giữa key cần thực nghiệm thật.

Offline PASS chỉ xác nhận phần mềm trong phép thử. Pilot/full thật qua audit mới xác nhận kỹ thuật đo; T11 mới đánh giá mô hình trong phạm vi dữ liệu. Không mức nào tự bảo đảm EIG thắng hoặc hội đồng chấp nhận. Giữ G6 OOD confident-wrong và các ca thiếu phân biệt giả thuyết trong báo cáo cuối.
