# CTN — Giai đoạn 3: Quan sát ECMP có kiểm soát

Đây là bộ công cụ thí nghiệm **trên chính topology Containerlab đang chạy**, không phải topology giả định.

## 0. Phạm vi và giới hạn

- Thử nghiệm đầu tiên là IPv4 + UDP, giữ nguyên IP nguồn/đích, TTL, IP ID, payload; chỉ thay đổi source port hoặc destination port ở từng nhóm. UDP checksum tất yếu được tính lại, không xem như một biến độc lập.
- Script đo **interface ra khỏi router ECMP** thông qua PCAP, không dùng `ping` hoặc `traceroute` để suy luận đường đi.
- Script **không chỉnh sửa** FRR, route, IP forwarding hoặc sysctl. Tự xác minh các điều kiện trước khi chạy.
- Sau khi có kết quả cổng UDP vững chắc, mới mở rộng sang thay IP nguồn/đích và protocol, tùy topology và RQ thực tế.
- Mã được kiểm tra cú pháp/logic tạo phương án, nhưng **chưa chạy trên Ubuntu VM/topology của bạn**, vì không có quyền truy cập máy ảo của bạn.

## 1. Xác định node thật, interface thật

Chạy trên Ubuntu VM, tại thư mục chứa topology:

```bash
sudo containerlab inspect -t ctn-ecmp.clab.yml
sudo containerlab inspect interfaces -t ctn-ecmp.clab.yml
docker ps --format '{{.Names}}'
sed -n '/^[[:space:]]*links:/,$p' ctn-ecmp.clab.yml
```

Chọn:

- `SOURCE`: container phát gói ở đầu đường đi, ví dụ `clab-ctn-ecmp-h1` **chỉ khi đúng tên đó xuất hiện**.
- `ROUTER`: container có ECMP thực sự ở data plane, ví dụ `clab-ctn-ecmp-r1` **chỉ khi đúng tên**.
- `DST_IP`: IP data-plane của đích, **không phải IP quản trị `eth0`/management**.
- `EGRESS`: tối thiểu hai interface data-plane ở `ROUTER` nằm trên các next-hop ECMP, ví dụ `eth2 eth3` **chỉ khi khớp topology**.

Lệnh kiểm tra, thay `...`:

```bash
R='TÊN_CONTAINER_ROUTER_THẬT'
S='TÊN_CONTAINER_SOURCE_THẬT'
D='IP_ĐÍCH_THẬT'
RPID=$(docker inspect -f '{{.State.Pid}}' "$R")
SPID=$(docker inspect -f '{{.State.Pid}}' "$S")
sudo nsenter -t "$RPID" -n ip -4 route show table main
sudo nsenter -t "$RPID" -n sysctl net.ipv4.ip_forward
sudo nsenter -t "$RPID" -n sysctl net.ipv4.fib_multipath_hash_policy
sudo nsenter -t "$SPID" -n ip -4 route get "$D"
# Nếu router chạy FRR:
docker exec "$R" vtysh -c "show ip route $D"
```

Phải xác nhận route thực tế trong kernel trỏ đến >=2 next-hop. Nếu chỉ có một next-hop, dừng ở đây và sửa mạng ở giai đoạn 2B. `vtysh` cho biết trạng thái FRR, không thay thế việc kiểm tra kernel FIB. Nếu route dùng nexthop object, thử `sudo nsenter -t "$RPID" -n ip nexthop show`.

## 2. Cài đặt trên Ubuntu VM (host)

```bash
sudo apt update
sudo apt install -y python3-scapy tcpdump iproute2 util-linux
/usr/bin/python3 -c 'from scapy.all import IP, UDP, PcapReader; print("Scapy OK")'
```

Sao chép `ecmp_g3.py` từ gói này vào máy ảo, ví dụ `~/ctn-ecmp/ecmp_g3.py`.

## 3. Thử trên trạng thái hiện tại — KHÔNG đổi sysctl trước

Ghi giá trị chính sách hiện hành:

```bash
sudo nsenter -t "$RPID" -n sysctl net.ipv4.fib_multipath_hash_policy
```

Sau đó chạy (THAY tất cả giá trị mẫu bằng topology thật):

```bash
sudo /usr/bin/python3 ecmp_g3.py run \
  --source "$S" \
  --router "$R" \
  --dst "$D" \
  --egress eth2 eth3 \
  --count 32 --repeat 5 --seed 2026 \
  --out ./runs/original
```

`--egress` ở đây phải dùng tên thực tế. Mỗi biến thể gửi 5 packet; 32 biến thể source port, 32 biến thể destination port, 1 baseline. Tổng cộng `(1 + 32 + 32) * 5 = 325` packet.

Script xuất:

- `plan.json`: thứ tự thử có thể tái lập, 5-tuple dự kiến.
- `egress_eth*.pcap`: gói trên mỗi ngõ ra ở router.
- `flows.csv`: từng 5-tuple, số lượng quan sát, đường ra, trạng thái kiểm định.
- `summary.csv`: số flow đổi nhánh theo từng trường, khoảng Wilson mô tả.
- `router_routes_before.txt`, `router_routes_after.txt`, `environment.json`: bối cảnh thực nghiệm.
- `tcpdump_eth*.log`: tình trạng capture và packet loss của tcpdump.

Ví dụ **minh họa, không phải kết quả thật**: source_port 15/32 đổi nhánh còn destination_port 17/32 đổi nhánh → có bằng chứng cả hai port có thể tác động tới chọn nhánh. Nếu dưới policy 0 cả hai bằng 0, đó có thể là hành vi Layer 3 hợp lệ, không nhất thiết là lỗi.

## 4. Kiểm định có đối chứng (tùy chọn nhưng rất nên làm)

Sau khi lưu trạng thái gốc, nếu xác nhận router thực sự chạy Linux ECMP và bạn có quyền thay chính sách trong lab, chạy riêng hai phép thử sau:

```bash
# Lưu giá trị gốc trước khi thay đổi.
ORIGINAL=$(sudo nsenter -t "$RPID" -n sysctl -n net.ipv4.fib_multipath_hash_policy)

# Đối chứng âm: Layer 3
sudo nsenter -t "$RPID" -n sysctl -w net.ipv4.fib_multipath_hash_policy=0
sudo /usr/bin/python3 ecmp_g3.py run \
  --source "$S" --router "$R" --dst "$D" \
  --egress eth2 eth3 --count 32 --repeat 5 \
  --out ./runs/policy0

# Đối chứng dương: Layer 4
sudo nsenter -t "$RPID" -n sysctl -w net.ipv4.fib_multipath_hash_policy=1
sudo /usr/bin/python3 ecmp_g3.py run \
  --source "$S" --router "$R" --dst "$D" \
  --egress eth2 eth3 --count 32 --repeat 5 \
  --out ./runs/policy1

# Khôi phục (PHẢI chạy kể cả khi một thí nghiệm ở trên thất bại).
sudo nsenter -t "$RPID" -n sysctl -w "net.ipv4.fib_multipath_hash_policy=$ORIGINAL"
```

Không thay policy ở tất cả router nếu mục tiêu chỉ đo nút ECMP đầu tiên. Với nhiều nút ECMP, phải ghi rõ nút nào được thay đổi và nút nào được quan sát.

**Không** xem policy 1 như mô tả thiết bị thực tế nếu đang nghiên cứu theo hướng black-box. Đây chỉ là phép thử tính đúng đắn của phương pháp và một kịch bản cấu hình riêng.

## 5. Cách đọc kết quả

```bash
cat ./runs/original/summary.csv
head -n 12 ./runs/original/flows.csv
sudo /usr/bin/python3 ecmp_g3.py analyze --dir ./runs/original
cat ./runs/original/tcpdump_*.log
```

Chỉ suy luận khi baseline có `status=OK`, phần lớn tất cả `flows.csv` có `OK`, số packet quan sát bằng số dự kiến, route không đổi trong phiên, không có packet dropped đáng kể. Nếu gói chỉ đi một đường, kiểm tra route trong kernel, ingress/egress của router, chính sách hash và các tuyến có thể bypass router. Nếu capture trống, đối chiếu `src_ip` lấy từ `plan.json` với IP nguồn thực tế, đúng interface và BPF filter.

## 6. Tiêu chí hoàn thành

- Chứng minh một gói source→destination đi qua router ECMP bằng bảng định tuyến thật và PCAP ở interface ra.
- Cùng 5-tuple gửi lặp lại ổn định trên cùng next-hop (trừ khi thực nghiệm nhằm kiểm tra điều ngược lại).
- Có nhóm source-port và destination-port với ít nhất 32 lựa chọn/mỗi nhóm.
- Có kết quả gốc và (nếu phù hợp) đối chứng Layer 3/Layer 4, đều lưu PCAP, JSON, CSV.
- Tập dữ liệu có thể dùng cho các bước suy luận/bài toán chọn phép thử sau, nhưng CHƯA kết luận hiệu quả của EIG khi chưa thực nghiệm online theo ngân sách probe cố định.

## 7. Những điều không được kết luận vội

- Cùng nhánh **không đồng nghĩa** trường chưa tham gia hash; có va chạm khi ánh xạ nhiều giá trị hash vào ít next-hop.
- Phân bố 50/50 số flow không đồng nghĩa throughput 50/50.
- Quan sát ở nút đầu tiên không cho biết đầy đủ đường đi qua nhiều ECMP-router nối tiếp.
- Thay destination IP ở *prefix khác* làm đổi tuyến chọn theo LPM, không thể quy trực tiếp cho hash ECMP.
- Nếu muốn thay IP nguồn, IP đích hoặc protocol, cần thiết kế phép thử riêng với địa chỉ/route được cấu hình trước, tránh thay đổi đồng thời nhiều yếu tố.
