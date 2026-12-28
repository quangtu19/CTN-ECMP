# Mô hình hiện hành và phạm vi chứng minh

Tài liệu này mô tả conditional history theo effective key của model.py. Group-independent likelihood V1/V2 chỉ thuộc lịch sử, không dùng để giải thích inference hiện hành. Đại số/phần mềm đúng dưới mô hình, mô hình phù hợp dữ liệu và phép đo Linux hợp lệ là ba lớp bằng chứng riêng.

## Cơ chế và giả thuyết

Linux policy 3 dùng fib_multipath_hash_fields: bit 1/2/4 là source IP/destination IP/protocol, 16/32 là source/destination port. Mask 7/23/39/55 tạo ground truth G7. IP/protocol cố định; phép đo chỉ phân biệt vai trò port trong bối cảnh đó. H_L3 không xác nhận riêng từng trường IP/protocol. Policy 0/1 ở dữ liệu cũ được báo riêng.

Nguồn: https://docs.kernel.org/networking/ip-sysctl.html

RFC 2992 phân tích hash-threshold với giả định phân bố khóa. RFC là Informational, không đặc tả mọi chi tiết Linux hiện tại, không chứng minh port hữu hạn đều và không phải căn cứ pháp lý bảo đảm kết quả.

Nguồn: https://www.rfc-editor.org/rfc/rfc2992.html

Mapping kernel với seed cố định là xác định trong điều kiện ổn định. Xác suất phía dưới biểu diễn thiếu thông tin về ánh xạ khi lấy mẫu key, không nói Linux tung ngẫu nhiên mỗi packet. Mapping seed không được bảo đảm qua kernel version; container chia sẻ kernel host.

## Likelihood latent theo effective key

Flow x có cặp port. k_h(x) là tuple rỗng, sport, dport hoặc (sport,dport) dưới H_L3/H_SPORT/H_DPORT/H_BOTH. IP/protocol cố định được lược khỏi ký hiệu. Unique 5-tuple không bảo đảm unique key theo h. Key khác vẫn có thể cùng egress; đổi port không đổi nhánh chưa đủ bác bỏ ảnh hưởng port.

Mỗi key k dưới h có latent Z_h,k thuộc K nhánh. Giả định prior Z đều 1/K, độc lập giữa các key khác nhau. Emission với epsilon=.02 cho primary:

P(Y=y | Z=z) = (1−epsilon) 1[y=z] + epsilon/K.

Với history D, posterior latent:

q_h,k(z | D) ∝ (1/K) × tích_{j: k_h(x_j)=k} P(y_j | Z=z).

Likelihood dự đoán có điều kiện:

L_h(y | x,D) = tổng_z P(y | Z=z) q_h,k_h(x)(z | D).

Key chưa thấy có predictive 1/K; key đã thấy dùng lịch sử của chính key. Code dùng logweights để giảm underflow. Epsilon là contamination khai báo, không phải tỷ lệ mất packet đo được. Sau một quan sát noisy của cùng key, predictive vẫn tích phân latent; không thay nó bằng công thức group cũ coi nhánh baseline là latent đã biết chắc.

Ba packet baseline dùng validation, chỉ một reference vào D. Khi prior latent đối xứng, nhánh baseline có marginal 1/K như nhau cho mọi h nên không đổi prior H đều. Sanity không cập nhật. Với quan sát mới:

p(h | D,x,y) = p(h | D)L_h(y | x,D) / tổng_h' p(h' | D)L_h'(y | x,D).

Update trước rồi thêm (x,y) vào history. Chain rule cho phép nhân conditional lần lượt. Test enumeration độc lập gán mọi Z ở ví dụ nhỏ và so predictive/joint posterior của code; xác nhận công thức trong phép thử, không xác nhận giả định đều/độc lập của hash Linux.

## EIG và phân biệt giả thuyết

p(y | x,D) = tổng_h p(h | D)L_h(y | x,D).

EIG(x | D) = H(Y | x,D) − tổng_h p(h | D)H(Y | x,h,D)

= H(H | D) − kỳ vọng_Y H(H | D,x,Y).

Entropy dùng log2, gain đơn vị bit. Test so cả hai biểu diễn mutual information ở history có key lặp. Gain tính từng candidate, không chỉ tên group. choose nhận posterior/history/candidate/interface/baseline/RNG, không nhận truth/sysctl. Epsilon truyền nhất quán qua conditional/predictive/update/gain/choose/scores; primary giữ .02.

Thông tin về H không đồng nghĩa chất lượng dự đoán egress hay coverage. Nghiên cứu Prediction-Oriented Bayesian Active Learning phân biệt EIG và EPIG; gói này dùng EIG, không triển khai EPIG.

Nguồn: https://proceedings.mlr.press/v206/bickfordsmith23a.html

model_identifiability.csv so total variation các cặp H với candidate đại diện và history baseline. Không chứng minh mọi pool/history/chuỗi hữu hạn hoặc greedy EIG đều phân biệt được. G6 OOD minh họa quan sát thiếu phân biệt có thể tạo confident-wrong. Không gọi G7 closed-set là đã giải quyết OOD.

## Scoring và uncertainty

Holdout từng marginal dùng posterior H/history training, không cập nhật bằng outcome holdout trước đó. Log-loss trung bình −ln p(y), Brier trung bình tổng_K (p_i−1[i=y])², thấp hơn tốt hơn. Log-loss đơn vị nat, entropy bit. Proper scoring rules đánh giá phân phối dự đoán, không thay accuracy nhãn H.

Nguồn: Gneiting và Raftery 2007, Strictly Proper Scoring Rules, Prediction, and Estimation: https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf

MAP theo METRICS_LOCK.json: exact tie thứ tự H cố định; near-tie 1e-12 báo sensitivity. Confidence là độ tập trung mô hình, không phải confidence interval của accuracy. Bootstrap cluster ba hash seed mang tính mô tả; packet/prefix không độc lập. Báo từng seed và ca sai, không chọn CI thuận lợi để khẳng định chung.

## Mỗi loại bằng chứng cho phép nói gì

Test/replay hỗ trợ đại số, hành vi phần mềm và nhất quán dữ liệu. Config/capture/restore thật phải qua pilot thật. Stability, uniformity, phụ thuộc giữa key và likelihood cần chẩn đoán thật T11 theo kế hoạch T07. Default giữ nguyên sau full; sensitivity fixed-action không chứng minh hiệu quả re-selection. Một kernel, static 2/4 nhánh, IP/protocol cố định và closed-set bốn profile giới hạn phạm vi. Không mở rộng kết luận sang router khác, weighted ECMP, Internet hay hội tụ.

Mỗi kết luận bảo vệ cần nối nguồn, điều kiện đo, raw data, audit, score và giới hạn. Nguồn tham khảo không chứng nhận code, kết quả hoặc yêu cầu chính thức của trường; yêu cầu hành chính/pháp lý riêng cần văn bản tương ứng. Kết quả EIG không hơn đối chứng vẫn là kết quả nghiên cứu hợp lệ nếu đo đúng và giải thích được.
