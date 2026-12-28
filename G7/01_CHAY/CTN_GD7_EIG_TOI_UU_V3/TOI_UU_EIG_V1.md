# Tối ưu EIG V1 trong phạm vi đề cương

Gói mới giữ nguyên câu hỏi suy luận hash ECMP, Sequential/Random/EIG, topology/FIB2/4, hypothesis, prior=.25, epsilon=.02, pool/holdout, budget và tie-break. Không thêm mục tiêu coverage hoặc phương pháp mới. Thay đổi là cách tổ chức tính toán: sufficient statistics mỗi effective key, cache conditional/gain cục bộ mỗi lời gọi, dùng lại conditional trong entropy/predictive. Không có cache liên run/history. audit.py dùng model_reference.py đóng băng để replay độc lập, không dùng lại bản tối ưu để tự xác nhận.

Measurement schema vẫn T04; định danh gói là checksum. Không resume pilot/full FIX1 bằng mã mới, không gán timer benchmark offline vào raw cũ. Gói chưa được nghiệm thu acquisition packet thật riêng. Dữ liệu full FIX1 đã xem dùng làm kiểm chứng tương đương và phát triển, không phải holdout xác nhận một thuật toán mới.

Nghiệm thu offline tại G7_CAI_TIEN_01/evidence: 4 test equivalence,67 test kế thừa với model substitution;618240 gain,7680 lựa chọn/tie/RNG state,23040 posterior update,3600 score prefix trên240 run thật khớp chính xác bản reference. Các lỗi finite-budget/confident-wrong/coverage giữ nguyên, không tuyên bố accuracy tăng nhờ tối ưu tương đương.

Benchmark compute-only có192 trạng thái được chọn theo K/profile/hash seed/flow seed/step,7 lặp xen kẽ thứ tự, warm-up, tính cả dựng cache. Báo raw và median/IQR, không coi các context/repeat là mẫu độc lập để kiểm định population. Kernel/Python và trạng thái máy ảnh hưởng số đo. Tốc độ tổng mạng chưa được đo lại, không lấy speedup chọn probe để suy end-to-end speedup. Bản này tối ưu chi phí tính toán đúng chỉ số G7, không đổi phương pháp sang đa mục tiêu.

Trong PROTOCOL.md/README.md kế thừa, thông số thiết kế vẫn giữ nhưng tình trạng dữ liệu thật/nguồn T09 là hồ sơ bản FIX1. Tài liệu này có hiệu lực cho phần khác biệt tối ưu. Muốn đánh giá end-to-end bản mới phải lập phiên so sánh runtime cùng điều kiện và output mới; chưa có lệnh full mạng thật mới được yêu cầu ở bước này.
