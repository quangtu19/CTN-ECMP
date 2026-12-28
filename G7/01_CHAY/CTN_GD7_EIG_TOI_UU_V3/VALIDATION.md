# Tình trạng kiểm chứng gói T09

Gói T09 chuẩn hóa tài liệu, kế thừa T01–T07; measurement schema vẫn T04. MANIFEST và campaign.code phân biệt phiên bản. Bộ kiểm thử trước T08 có 58 bài gồm 18 hồi quy và 40 bài T01–T07. T08 phải verify tài liệu/các hằng số/link nội bộ, chạy lại offline và pilot synthetic của chính gói T09 trước khi nghiệm thu; bằng chứng nằm ngoài thư mục mã.

Đã có các lớp kiểm tra phần mềm: Bayes/EIG/joint latent enumeration; common pool/holdout; strict schema/replay/raw parser fixture; failed-attempt journal; restore/readback/signals trên router giả; timer bằng đồng hồ kiểm soát; lock subprocess/campaign signature; MAP và sensitivity. Fake router/capture và SHA256 simulator không phải Linux ECMP thật.

Chưa có packet thật G7 đã nghiệm thu. T09 siết truy nguyên qua certify_history/receipt; nghiệm thu riêng tại hồ sơ T09. T10 cần pilot thật để xác nhận custom mask, iproute2, parser/capture, sender acknowledgement, restore và chi phí ghi log; T11 đánh giá likelihood; T12 full thật; T13 hoàn thiện hồ sơ và người học giải thích kết quả. Không gọi offline PASS là mô hình đã được xác nhận hoặc EIG thắng.

Nguồn G1–G6 đã có raw riêng, gồm G6 V6 831 run/254712 probe trong hồ sơ trước; kiểm tra lại phải trỏ đúng bộ dữ liệu và cùng mã lịch sử. G6 OOD tự tin sai cần giữ. T08 không xác nhận mới các số lịch sử chỉ bằng việc trích tài liệu.
