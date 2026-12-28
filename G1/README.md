# CTN - Giai đoạn 1: Lab ECMP bằng Containerlab + FRRouting

## Mục đích

Lab gồm 5 node: S -> R1 -> (R2 hoặc R3) -> D. R1 có **hai next-hop** đến loopback `10.0.99.2/32` tại D, được FRR cấu hình và Linux kernel thực thi hash ECMP. Mọi thử nghiệm UDP có cùng địa chỉ nguồn và đích; chỉ đổi cổng nguồn khi sweep.

**Lưu ý:** Đây là cấu hình được xây dựng từ tài liệu chính thức và được kiểm tra cú pháp YAML/shell; **chưa chạy kiểm thử end-to-end với Docker/Containerlab ở môi trường soạn**. Hãy chạy các lệnh kiểm tra trên Ubuntu trước khi dùng dữ liệu nghiên cứu.

## Yêu cầu hệ thống

- Ubuntu 24.04 LTS (máy thật hoặc VM), Docker Engine, Containerlab >= **0.81** (dùng `kind: frr` / `daemons` native), quyền `sudo`.
- Host cần `git`, `curl`, `tcpdump`, `nsenter` (gói util-linux), Docker CLI.
- Không dùng lab này trên máy chủ đang chạy dịch vụ sản xuất. Containerlab mặc định có thể chạy container privileged.

## Cài thành phần cơ bản

```bash
sudo apt update
sudo apt install -y ca-certificates curl git tcpdump util-linux
```

Cài Docker Engine theo hướng dẫn Ubuntu chính thức: https://docs.docker.com/engine/install/ubuntu/ . Kiểm tra bằng `sudo docker run --rm hello-world`.

Cài Containerlab theo https://containerlab.dev/install/ . Bộ cài một lần được cung cấp chính thức tại `https://containerlab.dev/setup`; nên đọc script trước khi chạy quyền root. Sau cài đặt, kiểm tra `containerlab version`, yêu cầu 0.81+.

## Các file

- `ctn-ecmp.clab.yml`: khai báo 5 node, interface, kết nối và địa chỉ IP.
- `Dockerfile.host`: tạo image host `ctn-host:stage1` có Python, Scapy, ping.
- `frr/*.conf`: cấu hình FRR tĩnh, R1 cài 2 next-hop ECMP.
- `probe.py`: gửi UDP, lặp cùng flow + quét 64 source port.
- `analyze.py`: đọc pcap trên hai cổng ra R1, thống kê đường đi theo source port.
- `scripts/check.sh`: kiểm tra routing, forwarding và ICMP.
- `scripts/run-experiment.sh`: bật L3/L4, thu pcap và phân tích.

## Dựng mạng

Đứng ở thư mục chứa `ctn-ecmp.clab.yml`:

```bash
sudo docker build -t ctn-host:stage1 -f Dockerfile.host .
sudo containerlab deploy -t ctn-ecmp.clab.yml
sudo containerlab inspect -t ctn-ecmp.clab.yml
sudo bash scripts/check.sh
```

Điểm kiểm tra quan trọng:

```bash
sudo docker exec clab-ctn-ecmp-r1 vtysh -c 'show ip route 10.0.99.2/32'
sudo docker exec clab-ctn-ecmp-r1 ip -4 route show 10.0.99.2/32
sudo docker exec clab-ctn-ecmp-r1 sysctl net.ipv4.fib_multipath_hash_policy
sudo docker exec clab-ctn-ecmp-s ping -c 3 10.0.99.2
```

R1 phải có 2 `nexthop`, với gateway `10.0.12.2` qua `eth2` và `10.0.13.2` qua `eth3`. R2/R3 có route đến `10.0.99.2`; D có địa chỉ loopback này và route trả về S.

## Thực nghiệm L3/L4

```bash
sudo bash scripts/run-experiment.sh l3
sudo bash scripts/run-experiment.sh l4
```

Mỗi lượt gồm 12 probe liên tiếp có cùng UDP 5-tuple và 128 probe từ 64 source port khác nhau (mỗi port 2 lần). Hai interface phía R1 được bắt gói trực tiếp bằng `nsenter + tcpdump`, không phụ thuộc ICMP/traceroute. Capture và tóm tắt lưu ở `captures/l3-*` hoặc `captures/l4-*`.

**Dự kiến:** L3: thay source port nhưng giữ source/destination IP cùng protocol thì cùng nhánh; L4: nhiều source port có thể đi cả hai nhánh; mỗi source port duy trì nhánh ổn định nếu mạng không đổi. Nếu L4 chỉ thấy một nhánh, cần kiểm tra route và số port đã thử trước khi kết luận.

## Dọn lab

```bash
sudo containerlab destroy -t ctn-ecmp.clab.yml --cleanup
```

> Các file `captures/` nằm ngoài thư mục runtime do Containerlab tạo và không bị lệnh destroy xóa.

## Troubleshooting

1. `Error: unknown kind frr` hoặc `daemons` không hợp lệ: nâng Containerlab lên >=0.81, kiểm tra bằng `containerlab version`.
2. `Image not found`: xác minh khả năng tải `quay.io/frrouting/frr:containerlab-10.7.1` và image tự build `ctn-host:stage1`.
3. Không có `nexthop` trong kernel: đọc `vtysh show ip route`, kiểm tra interface R1 (`ip -br addr`) và các route FRR.
4. Ping fail: kiểm tra `net.ipv4.ip_forward=1` trên R1, R2, R3, route trả về từ D và `rp_filter`.
5. Captures rỗng: xem `captures/*-r2.log`, `captures/*-r3.log`, kiểm tra quyền `nsenter`/`tcpdump`, tên interface `eth2`/`eth3`, ICMP ping trước.
6. `docker ... permission denied`: chạy qua `sudo`, không cần thêm user vào nhóm docker (nhóm này tương đương quyền root).
7. Thay đổi hình thái hash khi restart: ghi lại `uname -a`, giá trị `fib_multipath_hash_policy`, và nên cố định `fib_multipath_hash_seed` nếu kernel hỗ trợ; kiểm chứng ảnh hưởng trước khi so sánh lặp lại.

### Mốc hoàn thành Giai đoạn 1

- [ ] Topology có đủ 5 node và các kết nối đúng.
- [ ] R1 hiển thị 2 next-hop ECMP **trong Linux FIB**, không chỉ trong cấu hình FRR.
- [ ] Ping S đến loopback D thành công.
- [ ] Thu được PCAP cho hai nhánh ở R1, thống kê được nhánh trên từng source port.
- [ ] L3/L4 có thể cấu hình, tái chạy, kèm file CSV và PCAP có tên rõ ràng.
