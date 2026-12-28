# Phục hồi lab G7 sau ngắt cưỡng bức hoặc mất điện

Áp dụng cho gói T03 và run có recovery_snapshot.json. Các lệnh này dành cho Terminal người dùng, chưa thực thi trên lab thật trong task T03.

## 1. Dừng và giữ bằng chứng

Không chạy tiếp full, không xóa folder lỗi, không chạy setup trước khi lưu trạng thái vì setup sẽ thay cấu hình. Xác định tiến trình acquisition/capture cũ đã dừng. Có thể xem danh sách:

    ps -eo pid,ppid,args

Đối chiếu g7.py, đường dẫn output và tcpdump gắn namespace G7. Chỉ dừng đúng PID đã xác định; không dùng lệnh dừng toàn bộ tcpdump/lab trên máy. Khóa recovery ngăn acquisition hợp tác cùng khóa; không bảo đảm phát hiện capture mồ côi hay chương trình ngoài. Nếu chưa xác định được tiến trình, giữ output và nhờ kiểm tra trước khi apply.

## 2. Chọn run và thư mục bằng chứng mới

Trong thư mục mã T03, đặt đường dẫn tuyệt đối tới run bị gián đoạn. Thay giá trị ví dụ bằng đường dẫn thật:

    CTN_INTERRUPTED_RUN='/duong/dan/tuyet/doi/toi/run-bi-ngat'
    CTN_RECOVERY_INSPECT='/duong/dan/tuyet/doi/toi/kiem-tra-phuc-hoi-moi'
    CTN_RECOVERY_APPLY='/duong/dan/tuyet/doi/toi/ket-qua-phuc-hoi-moi'
    python3 -B g7.py verify

Hai thư mục kết quả phải chưa tồn tại và nằm ngoài run. Không sử dụng đường dẫn ví dụ nguyên trạng.

## 3. Đọc trạng thái trước, chưa thay cấu hình

    sudo python3 -B recover_lab.py --input "$CTN_INTERRUPTED_RUN" --output "$CTN_RECOVERY_INSPECT"

Cần mode INSPECT_ONLY; xem inspection.json. Lệnh kiểm tra đúng prefix, kernel và ID/image của R1 so snapshot. Nếu container đã bị tạo lại hoặc kernel đổi, lệnh từ chối apply snapshot cũ. Khi đó giữ run cũ, dựng/kiểm tra lab mới bằng setup_lab.sh rồi bắt đầu campaign mới; không tuyên bố đã phục hồi đúng phiên cũ.

Nếu thiếu snapshot, không suy đoán cấu hình cũ. Giữ folder lỗi, ghi rõ không có snapshot hợp lệ. Có thể dựng lại lab chuẩn bằng setup sau khi đã lưu bằng chứng nhưng đó là reset lab, không phải restore snapshot cũ.

## 4. Khôi phục snapshot sau khi các tiến trình cũ đã dừng

    sudo python3 -B recover_lab.py --input "$CTN_INTERRUPTED_RUN" --output "$CTN_RECOVERY_APPLY" --apply

Lệnh phục hồi route và từng sysctl, đọc lại và lưu recovery_result.json. Chỉ coi cấu hình đã khôi phục khi restored=true, configuration_restored=true, errors=[] và deferred_signals=[]. Nếu lỗi, vẫn giữ báo cáo từng bước và trạng thái cuối; không chạy acquisition tiếp.

Run cũ không bị sửa thành FINISHED, không được chấm điểm. Recovery riêng không chứng minh capture của run cũ đúng hoặc đầy đủ. START thiếu END là lần thử chưa kết thúc; không coi packet đó chắc chắn đã gửi/chưa gửi. Ghi sự cố/lần chạy lại trước khi quyết định campaign tiếp theo theo quy tắc phiên bản.

## 5. Kiểm tra lab trước khi thu dữ liệu lại

recover_lab.py kiểm tra route/sysctl R1, không xác nhận toàn bộ liên kết, nguồn/D hay packet data-plane. Khi quay về lab chuẩn bốn nhánh, chạy g7.py check; nếu snapshot ban đầu hai nhánh, check hiện yêu cầu bốn nhánh nên cần lưu trạng thái rồi setup lab chuẩn có chủ đích. Sau setup/check phải chạy pilot packet thật hợp lệ trước full theo kế hoạch G7. Không trộn output phiên bản cũ và mới.
