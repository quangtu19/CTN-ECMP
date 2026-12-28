# T05 — Khóa và danh tính campaign

T05 giữ metadata measurement schema T04, dùng checksum gói và campaign environment mới để phân biệt phiên bản. Dùng output mới. Lấy khóa trước verify, kiểm tra pilot, tạo thư mục và ghi campaign.json; khóa giữ tới hết acquisition. Hai tiến trình dùng cùng khóa không thể cùng khởi tạo. Setup/recovery vẫn dùng khóa lab chung. Tiến trình ngoài không theo khóa có thể làm thay đổi lab; readback/sanity/capture vẫn cần thiết.

Mỗi run kiểm tra checksum và môi trường trước khi tạo/tiếp tục, adapter kiểm tra lại môi trường trước capture/configure. Kernel, Python, image digest các node, Docker server version, containerlab version tạo signature; container ID không nằm trong signature vì có thể thay khi deploy lại. Snapshot recovery T03 vẫn bắt đúng ID để tránh apply nhầm container cũ. Full yêu cầu pilot đủ 16/16 cùng gói, kiểu dữ liệu và signature. Resume chỉ skip run FINISHED đã audit; thư mục lỗi/dở làm dừng, không xóa/overwrite/retry tự động.

Kiểm tra checksum không tạo snapshot file bất biến trong RAM: vẫn cấm sửa mã/protocol khi chạy. Nếu thay file giữa các bước, kiểm tra trước/sau run làm dừng và giữ output; dữ liệu phải điều tra trước khi dùng. Audit campaign kiểm tra environment của từng run. Thay environment phải có campaign/version phù hợp và pilot mới, không đổi campaign.json để lách kiểm tra.

5 test T05 kiểm tra signature ID/image, khóa bận không tạo output, manifest lỗi không tạo output, resume run lỗi không chạy lại và full khác môi trường không bắt đầu. Kiểm tra subprocess khóa thật bổ sung trong bằng chứng T05. Chưa có acquisition mạng thật; T10 còn chờ.
