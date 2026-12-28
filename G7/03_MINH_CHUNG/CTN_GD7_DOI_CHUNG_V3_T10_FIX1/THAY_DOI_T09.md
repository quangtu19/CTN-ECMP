# T09 — Liên kết lịch sử với dữ liệu đã replay

Trước T09, analyze --history đọc 6 CSV G4/G5 nhưng provenance chỉ ghi campaign/input archives, không hash chính CSV hoặc đối chiếu giá trị accuracy với run summary. T09 bắt buộc history receipt từ certify_history.py trước khi tạo bảng lịch sử. Lệnh certify chạy lại history_analysis đầy đủ: raw audit G1–G5/Adaptive/V5 và replay V6, fingerprint nguồn trước/sau, giữ OOD G6. Sau đó đối chiếu 60 hàng mỗi CSV với từng seed/mode summary/metadata: MAP, correct, truth, số probe, kernel và không thiếu/trùng mẫu. Không sửa CSV gốc; sai lệch làm dừng.

history_receipt.json liên kết toàn bộ input_sha256.json, output_sha256.json, status, hash mã replay và sáu CSV thực tế. Analyze kiểm tra lại toàn bộ nguồn/receipt trước và sau khi sử dụng, đưa receipt vào historical_source_sha256.json. Đầu ra cũ không có receipt không được tự chấp nhận. Checksum không là chữ ký bảo mật chống sửa đồng bộ nguồn + receipt + mã; chỉ bảo đảm truy nguyên/nhất quán cục bộ trong quy trình đã chạy. Không yêu cầu CSV bất lợi phải bị loại; đúng kỹ thuật nhưng accuracy thấp vẫn được giữ.

    python3 -B certify_history.py --input "$CTN_OLD" --output "$CTN_G7_OUT/history_certified"
    python3 -B g7.py analyze --input "$CTN_G7_OUT/pilot" --output "$CTN_G7_OUT/pilot_analysis_with_history" --history "$CTN_OLD" --history-audit "$CTN_G7_OUT/history_certified"

Dùng output mới. Chứng nhận lịch sử là read-only với nguồn; import mã nguồn lịch sử theo cách replay đã dùng, bật -B để không tạo bytecode trong nguồn. Chỉ dùng bộ mã nguồn/dữ liệu của người dùng đã rà soát; không áp dụng lệnh này cho archive không tin cậy. Không tự biến kết quả lịch sử thành cùng protocol G7. G4/G5 chỉ descriptive, G6 bài toán khác giữ riêng, không gộp accuracy hoặc giả làm paired test.
