# Tiêu chí quyết định thử likelihood trên packet thật

Ứng viên ε = 0,005 xuất phát từ hai ca 2-way/both được sửa trong replay FIX1. Hai ca cùng một hash seed và replay giữ nguyên probe cũ. Do đó, phép đo mới kiểm tra khả năng tự chọn probe và lặp lại hiệu ứng qua nhiều hash seed. Dùng cùng transport persistent/immediate và kiểm tra cấu hình idempotent ở cả hai nhánh. Giữ cách ghi checkpoint chuẩn. Tất cả phương pháp chạy 32 training probe, đánh giá prefix 2, 4, 8, 16, 32, holdout 24 probe tách trước. Số liệu ở ngưỡng 0,95 được tính từ lịch sử đã thu.

Ma trận, thứ tự hai mức ε và tập seed lấy từ kế hoạch V3. Pilot có 16 cặp. Tập phát triển có 240 cặp, 30 mỗi K/profile. Tập xác nhận có 400 cặp, 50 mỗi K/profile. Mỗi cặp gồm hai cấu hình, mỗi cấu hình đo đủ ba phương pháp và 195 probe. Phân tích tập phát triển chỉ có hiệu lực khi toàn bộ run qua audit packet, provenance, cấu hình, ánh xạ chung và khôi phục lab.

Tiêu chí sau đây được chốt trước lần thu pilot thật. Đây là quy tắc sàng lọc được chọn cho đồ án, với mức tối thiểu 2/30 dựa trên độ lớn tín hiệu quan sát ban đầu trong FIX1. Nó là ngưỡng thực dụng, không phải bài kiểm định suy rộng hay mức sai số do đề cương quy định. Ở ngân sách chính 8 training probe, ứng viên chỉ tiến sang tập xác nhận khi đồng thời thỏa các điều kiện sau.

1. 2-way/both tăng ròng ít nhất hai ca MAP đúng, tăng ở ít nhất hai trong ba hash seed và không seed nào giảm ròng tại nhóm này.
2. Không nhóm K/profile nào giảm quá một ca MAP đúng. Không tăng tổng số ca EIG sai ở lần vượt ngưỡng 0,95 trước hoặc tại probe 8. Báo cả số lần vượt ngưỡng theo nhóm.
3. Log-loss holdout trung bình 2-way/both không tăng. Coverage trung bình tại bất kỳ nhóm nào không giảm quá lượng tương đương một nhánh trong 30 lượt đo. Các giới hạn này bảo vệ hai chỉ số ngoài accuracy và được áp dụng như cổng sàng lọc chứ không được diễn giải như chứng minh tương đương.

Nếu qua cổng, ghi quyết định và khóa tiêu chí cụ thể cho tập xác nhận trước khi thu tập đó. Nếu trượt cổng, giữ ε = 0,02, báo đủ tác động cùng các ca sai và giữ các seed xác nhận khoanh riêng. Mọi suy rộng từ tập phát triển đều giới hạn ở các seed, kernel, cấu hình và điều kiện đo đã ghi.
