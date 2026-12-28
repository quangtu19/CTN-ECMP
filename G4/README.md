# CTN — GIAI ĐOẠN 4

**Chủ đề:** Tự động phát UDP probe, quan sát ECMP egress và thử nghiệm Bayesian EIG.

**Nguồn thiết kế:** Tiến trình giai đoạn 1–3 trong dự án CTN. **Chưa đối chiếu được file tổng hợp Word của giai đoạn 3 trong cuộc trò chuyện hiện tại.** Vì vậy các tham số topology, container, IP và cổng giao tiếp **không được giả định**; phải kiểm tra trực tiếp từ máy thực nghiệm.

## Phạm vi và ý nghĩa

- **4A:** Khởi động lại topology đã có, xác minh tuyến ECMP và hash policy.
- **4B:** Phát probe UDP, kiểm soát source port / destination port.
- **4C:** Bắt gói chuyển tiếp ở router ECMP, xác định output interface của từng probe.
- **4D:** Dùng mô hình xác suất minh họa để lựa chọn probe có Expected Information Gain (EIG) lớn nhất.
- **4E:** Đối chiếu EIG với random probing ở cùng số lượng probe.

**Lưu ý học thuật:** Phần Bayesian ở đây là bản *prototype* minh họa logic active probing: giả định 2 nhánh ECMP cùng trọng số, mỗi thay đổi trường ảnh hưởng hash có xác suất chuyển nhánh 0.5, trường không ảnh hưởng có mức nhiễu 0.01. Điều này KHÔNG định danh chắc chắn cơ chế hash thật của Linux, không xác nhận độc lập nhân quả của mỗi header field, và KHÔNG mặc định EIG sẽ hơn random ở mọi điều kiện. Cần thử nhiều lần, nhiều trạng thái cấu hình, và kiểm tra khả năng tổng quát trước khi đưa ra kết luận thesis.

## Yêu cầu

- Ubuntu VM làm host, có quyền `sudo`, Docker + Containerlab đã cài.
- **Không cần cài Python hay tcpdump bên trong các container**: script dùng `nsenter -n` để chạy công cụ trên host ngay trong network namespace của S/R1.
- Host cài `python3`, `iproute2`, `util-linux` (cho `nsenter`), `tcpdump`.
- Topology giai đoạn 3 đang chạy; một router có **2 interface egress thuộc hai nhánh ECMP**.
- Biết **IP data-plane của D** và tên thực tế của container nguồn S, router R1. Không dùng IP `eth0` management.
- Không chạy load test song song trong lúc đo; chỉ một instance script phase4 chạy trên topology.

## Bước A — Kiểm tra môi trường

```bash
sudo systemctl start docker
sudo containerlab inspect --all
sudo docker ps --format 'table {{.Names}}\t{{.Status}}'
```

Nếu lab đã chạy thì không `deploy` thêm. Nếu chưa chạy, đi vào thư mục có topology rồi:

```bash
sudo containerlab deploy -t ctn-ecmp.clab.yml
```

Tên tệp ví dụ. Nếu tên topology khác, phải sửa tương ứng.

Cài công cụ host (nếu thiếu):

```bash
sudo apt update
sudo apt install -y python3 tcpdump iproute2 util-linux
```

## Bước B — Xác định tham số thật

Tại Terminal Ubuntu (thay TÊN thật từ `docker ps`):

```bash
S='clab-THAY-TEN-CONTAINER-S'
R='clab-THAY-TEN-ROUTER-ECMP'
D='clab-THAY-TEN-CONTAINER-D'

sudo docker exec "$R" ip -4 route show
sudo docker exec "$R" ip -br link
sudo docker exec "$R" sysctl net.ipv4.fib_multipath_hash_policy
sudo docker exec "$D" ip -4 -br addr
sudo docker exec "$S" ip -4 route show
```

Tìm tuyến ECMP trên R có **hai `nexthop`**, và ghi lại `dev` của hai nhánh (chẳng hạn `eth2` và `eth3`, chưa chắc giống). Tìm IP của D trên data interface, không dùng `eth0` (management). Nếu không có 2 next-hop, phải sửa/khôi phục route như ở giai đoạn 3 trước khi thử nghiệm tiếp.

## Bước C — Kiểm thử thủ công 1 gói UDP

Ví dụ hai interface output là `eth2`, `eth3` và IP data-plane D là `10.0.4.2`:

Terminal 1 — bắt gói từ router R:

```bash
DIP='10.0.4.2' # sửa lại theo kết quả thật
sudo docker exec "$R" tcpdump -nn -i any -Q out "udp and dst host $DIP"
```

Terminal 2 — gửi 1 gói từ S bằng Python bên trong S (nếu có python3):

```bash
sudo docker exec "$S" python3 -c 'import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("0.0.0.0",40000)); s.sendto(b"CTN4",("10.0.4.2",33434)); s.close()'
```

**Nếu container S không có Python:** thay bằng cách dùng `nsenter` từ Ubuntu host, sau khi gán PID của container:

```bash
SPID=$(sudo docker inspect -f '{{.State.Pid}}' "$S")
sudo nsenter -t "$SPID" -n -- python3 -c 'import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("0.0.0.0",40000)); s.sendto(b"CTN4",("10.0.4.2",33434)); s.close()'
```

**Nhớ sửa địa chỉ `10.0.4.2` trong lệnh Python theo IP thật.**

Nếu thấy `eth2 Out IP ... UDP` hoặc `eth3 Out IP ... UDP`, tức là đã có bằng chứng forwarding thực tế. Nếu thấy `eth0 Out`, route nguồn đang đi nhầm management. Nếu không thấy gì, kiểm tra dữ liệu ở Bước B trước khi tiếp tục.

## Bước D — Chạy script tự động

Đặt `phase4.py` và `analyze.py` trong thư mục làm việc, ví dụ `~/ctn-phase4/`.

Giả sử đã xác định đúng `S`, `R`, `DIP` và hai output interfaces `eth2 eth3` (đổi lại nếu khác):

```bash
sudo python3 phase4.py \
  --source "$S" \
  --router "$R" \
  --dst-ip "$DIP" \
  --ifaces eth2 eth3 \
  --mode eig \
  --probes 24 \
  --output results-phase4
```

Chạy baseline random ở cùng probe budget:

```bash
sudo python3 phase4.py \
  --source "$S" \
  --router "$R" \
  --dst-ip "$DIP" \
  --ifaces eth2 eth3 \
  --mode random \
  --probes 24 \
  --output results-phase4
```

Mỗi lần chương trình gửi 3 gói baseline giống hệt 5-tuple. Nếu baseline không đi qua cùng interface, chương trình sẽ dừng để tránh kết luận sai.

Chỉnh lại quyền kết quả rồi phân tích:

```bash
sudo chown -R "$USER":"$USER" results-phase4
python3 analyze.py --input results-phase4
```

Nếu muốn biểu đồ PNG:

```bash
sudo apt install -y python3-matplotlib
python3 analyze.py --input results-phase4
```

Lặp lại với seed khác (ví dụ `--seed 43`, `--seed 44`) và **đổi `--output` để không ghi đè thí nghiệm cũ**.

## Dữ liệu xuất ra

```text
results-phase4/
├── eig/
│   ├── metadata.json       # Router, policy, route, cấu hình đo
│   ├── tcpdump_raw.log     # Output tcpdump gốc
│   ├── observations.csv    # Mỗi hàng = một probe
│   └── summary.json        # Posterior, entropy cuối
├── random/                 # Cấu trúc tương tự
├── comparison.csv          # Entropy sau từng probe
└── comparison.png          # Nếu có matplotlib
```

### Cách đọc observations.csv

- `variation`: thay `sport`, `dport`, hay `both` so với baseline.
- `src_port`, `dst_port`: port dùng cho gói UDP.
- `egress`: output interface thực tế tại router ECMP.
- `flipped=1`: khác interface của baseline, không đồng nghĩa packet loss hay mất kết nối.
- `eig_bits`: thông tin kỳ vọng theo **mô hình giả định** trước khi gửi gói.
- `H_L3`, `H_SPORT`, `H_DPORT`, `H_BOTH`: xác suất hậu nghiệm của bốn giả thuyết.
- `tcpdump`: dòng quan sát gốc, tiện đối chiếu.

## Những điểm tuyệt đối không suy diễn

1. Chỉ nhìn `ip route get` không đủ để khẳng định packet thực sự đi qua cổng đó. Sử dụng `tcpdump` quan sát gói thật.
2. Không dùng `eth0` management làm kết quả ECMP.
3. Không kết luận thay đổi port *chắc chắn* làm đổi nhánh, ngay cả khi L4 hashing đang bật; các flow khác nhau có thể vẫn được hash vào cùng nhánh.
4. Hệ thống bắt gói không thấy packet là `MISSING`, không được xem đó là `flipped=0`.
5. Bayesian posterior thể hiện độ tin cậy **dưới giả định của mô hình**, không chứng minh hash của kernel đúng theo bốn giả thuyết đơn giản này.
6. Để so sánh EIG với random, giữ nguyên topology, policy, probe budget, và thực hiện nhiều lần với các seed/điều kiện riêng.

## Kiểm soát thực nghiệm (giai đoạn tiếp theo)

Trước hết đọc policy hiện có:

```bash
sudo docker exec "$R" sysctl net.ipv4.fib_multipath_hash_policy
```

Chỉ sau khi đã chạy thành công và ghi lại cấu hình ban đầu, có thể kiểm tra những điều kiện có chủ đích bằng cách thay hash policy của router. **Không thay sysctl khi chưa xác nhận quyền thực thi và phạm vi network namespace; cần lưu giá trị cũ để phục hồi.**

## Tài liệu kỹ thuật chính

- Containerlab — Inspect: https://containerlab.dev/cmd/inspect/
- Containerlab — Network: https://containerlab.dev/manual/network/
- Linux kernel — `fib_multipath_hash_policy`: https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html
- ip-route(8): https://man7.org/linux/man-pages/man8/ip-route.8.html
- tcpdump(1): https://man7.org/linux/man-pages/man1/tcpdump.1.html
