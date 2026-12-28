# T07 — Kế hoạch chẩn đoán khóa trước G7 thật

Default primary giữ epsilon=.02, prior đều; không hiệu chỉnh sau khi xem full. Epsilon là contamination của emission, không phải tỷ lệ mất packet đo được. Latent egress chung cho effective key lặp; giả định key khác nhau độc lập và đều vẫn cần kiểm chứng thực nghiệm. Kernel/seed thay đổi không tương đương nhiều router vật lý độc lập.

## Dữ liệu và phép kiểm

Pilot 12001–12002 dành vận hành/chẩn đoán; full 13001–13010 tách riêng. Không dùng holdout full để chọn tham số. likelihood_observations.csv/check/summary có predicted vs observed switch, surprisal, repeated-key fraction, theo K/profile/seed/method/phase/group. Baseline ba lần, sanity/holdout giữa phương pháp kiểm tra ổn định; nếu đổi mapping thì lỗi kỹ thuật, giữ run và dừng. Không loại run kỹ thuật hợp lệ do mô hình dự đoán sai.

T11 cần báo: độ ổn định cùng effective key theo ground truth, tỷ lệ nhánh và switch từng seed/group, residual/surprisal train prequential và holdout, log-loss/Brier của mô hình so dự đoán đều. Các quan sát thuộc cùng flow set/hash seed là phụ thuộc; không gộp thành packet độc lập. Nếu một nhóm residual CI mô tả không chứa 0, đánh dấu cần điều tra; không coi CI chứa 0 là chứng minh đúng. Lặp ít/ba seed chưa đủ để chứng minh random-function independence. Báo rõ “không đủ bằng chứng” nếu thiết kế không nhận dạng được tương quan. Không gắn ngưỡng pass accuracy để ép phù hợp mô hình.

Với key lặp, báo các lần ra nhánh khác trong trạng thái cấu hình cố định, không xem mỗi lần là key mới. Với key khác, báo phân bố và dấu hiệu phụ thuộc, nhưng không kết luận hash uniform độc lập phổ quát từ 24 holdout. Nếu cần phép đo bổ sung: development seeds 14001–14010, riêng khỏi pilot/full; protocol mới phải khóa số key/lần lặp trước chạy và giữ dữ liệu cũ. Chưa tạo campaign bổ sung trong T07, tránh ngầm thay ngân sách full.

## Độ nhạy đã định trước

Epsilon .005/.02/.05/.1; prior đều, nghiêng L3 (4:1:1:1), nghiêng BOTH (1:1:1:4). sensitivity.py replay Bayes/prediction trên đúng chuỗi hành động đã thu, nhãn FIXED_ACTION_REPLAY_NOT_RESELECTED. Công cụ không sửa nguồn hoặc chọn lại default. Hàm conditional/update/predictive/gain/choose/scores nhận cùng epsilon; prior được kiểm tra/chuẩn hóa. Test đối chiếu đồng nhất entropy EIG ở nhiều epsilon/prior/K.

Replay này chỉ đo độ nhạy suy luận cho dữ liệu cố định. Muốn kết luận EIG chọn probe khác với tham số mới hiệu quả hơn phải chạy acquisition mới, cùng pool/seed và đủ đối chứng theo kế hoạch riêng. Không dùng replay để nói đã thử re-selection thực tế. Không refit epsilon trên cùng holdout rồi gọi là kiểm chứng độc lập.

## Quyết định sau pilot

1. Lỗi capture/config/restore: dừng kỹ thuật, sửa có version và chạy lại pilot tương ứng.
2. Kỹ thuật hợp lệ nhưng mô hình sai lệch: giữ dữ liệu, báo phạm vi sai lệch; điều tra trước full. Nếu đổi mô hình, version/pilot mới, full chưa dùng để thiết kế.
3. Kỹ thuật qua, chẩn đoán chưa bác bỏ nhưng mẫu ít: ghi giới hạn và có thể chạy full như phép đánh giá đã khóa; không gọi mô hình đã được chứng minh.

T07 hoàn tất công cụ/kế hoạch khi test qua; chỉ T11 trên packet thật mới có kết luận thực nghiệm.
