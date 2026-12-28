# T03 — Khôi phục cấu hình có đối soát

Phiên bản CTN-G7-3-T03 kế thừa T01/T02, dùng output mới. Không resume campaign bản cũ. Model, pool, budget, ba phương pháp và topology giữ nguyên; lab prefix vẫn ctn-g7-v3 nên không chạy đồng thời các gói.

## Route được hỗ trợ

Một route IPv4 unicast tới 10.0.99.2/32, bảng main, scope global, protocol boot hoặc static, có 2 hoặc 4 nexthop khác nhau trong eth2–eth5. Gateway phải đúng lab, weight là số nguyên 1–256; giữ thứ tự nexthop và trọng số. Chấp nhận flags rỗng, các mặc định iproute2 có thể không in ra; canonicalization chuẩn hóa tên đích /32 và mặc định trước so sánh.

Từ chối trước phép đo mọi thuộc tính ngoài phạm vi: prefsrc, metric/metrics, nhid, encap, expires, tos, flags khác rỗng, bảng/scope/type/protocol khác và thuộc tính lạ ở route/nexthop. Không âm thầm bỏ chúng khi restore. Route thực tế của dữ liệu G6 cũ có dạng canonical được hỗ trợ; vẫn cần xác nhận đầu ra iproute2 trên lab G7 thật ở T10.

## Snapshot và quá trình restore

Live lưu recovery_snapshot.json bằng ghi tạm, fsync file, replace và fsync thư mục trước khi khởi tạo capture/cấu hình. Snapshot có route, ba sysctl hash, ID/image R1 và kernel. Cấu hình unsupported hoặc lưu snapshot lỗi làm dừng trước khi thay route.

Cleanup thử độc lập: đóng capture, khôi phục route, khôi phục từng fields/seed/policy, đọc lại route, đọc lại từng sysctl, so sánh toàn bộ thuộc tính route được hỗ trợ. Một lỗi không bỏ qua bước còn lại. Capture thử đóng cả hai bộ thu; lỗi terminate vẫn thử kill/join/đóng log. Lỗi khởi tạo capture lưu báo cáo riêng, giữ nguyên lỗi khởi tạo và lỗi cleanup phụ.

restoration.json luôn được cố gắng lưu, kể cả khi restore lỗi. Có steps, errors, route/sysctls cuối và deferred_signals. configuration_restored chỉ nói trạng thái cấu hình đọc lại khớp snapshot. restored chỉ true khi cấu hình khớp, không có lỗi thao tác/capture và không nhận thêm yêu cầu ngắt trong cleanup. Vì vậy lỗi capture có thể configuration_restored=true nhưng restored=false. Metadata không được FINISHED khi cleanup thất bại; giữ cả lỗi acquisition ban đầu và lỗi cleanup.

SIGINT/SIGTERM đầu tiên trong acquisition kích hoạt cleanup qua cơ chế KeyboardInterrupt. Trong cleanup, tín hiệu tiếp theo được hoãn và ghi lại để vẫn thử các bước hữu hạn; run không trở thành thành công. SIGKILL/mất điện không chạy finally: cần phục hồi thủ công theo PHUC_HOI_SAU_GIAN_DOAN.md. Không có bảo đảm khi lưu trữ hoặc kernel không đáp ứng.

## Kiểm chứng

00_OFFLINE.sh chạy 18 hồi quy, 6 T01, 5 T02 và 14 T03. Test T03 có 9 điểm lỗi độc lập, mismatch protocol/sysctl, lỗi đóng capture, lỗi đóng journal, snapshot, route không hỗ trợ, nhận dạng recovery, inspect không ghi cấu hình, apply recovery, SIGINT/SIGTERM ở start/configure/probe và trong cleanup. Router/capture giả; các tín hiệu được gửi thật tới chính tiến trình test, không gửi vào lab hay tiến trình người dùng.

Audit FINISHED thật T03 kiểm tra cả route canonical, snapshot/identity, nhật ký các bước khôi phục và attempts T02. Bộ test parser tạo fixture đầy đủ cho đường này; fixture không phải dữ liệu mạng thật. Chi phí ghi snapshot/cleanup mới thuộc đánh giá thời gian ở T04.
