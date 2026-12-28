# CTN — GIAI ĐOẠN 5: 4 ECMP NEXT-HOP + KIỂM ĐỊNH BAYESIAN EIG

## 0. Phạm vi, giới hạn và nguyên tắc

Bộ mã này **không sửa, không xóa lab `ctn-ecmp` 2 đường của giai đoạn 3–4**. Nó dựng lab **riêng** `ctn-ecmp4` với 7 node và 9 liên kết. Tệp data-plane và địa chỉ giữ nguyên sơ đồ ở giai đoạn trước cho các liên kết cũ, thêm R4/R5 và hai liên kết mới xuống D.

Mã này chưa được chạy trực tiếp trong Ubuntu VM của người dùng. Các phép kiểm đã thực hiện khi đóng gói: cú pháp Bash/Python, YAML, ví dụ parse tcpdump, unit test công thức EIG, thử tổng hợp thống kê trên dữ liệu giả lập. **Không tuyên bố các kết quả mô phỏng là kết quả thực nghiệm.**

Giới hạn: đây là mô hình nhận diện **tập trường L4 ảnh hưởng đến hash**, KHÔNG khôi phục thuật toán hash/kernel seed thực tế. EIG xếp hạng **nhóm can thiệp** `sport`, `dport`, `both`, không tính EIG riêng cho từng giá trị port. So sánh entropy chỉ cho biết mức tự tin *nội bộ* của mô hình; bằng chứng cần có là đúng ground truth, log-loss holdout và quan sát packet thật.

## 1. Tập tin

| Tệp | Chức năng |
|---|---|
| `ctn-gd5-4ecmp.clab.yml` | Lab độc lập với S, R1–R5, D |
| `ctn_gd5_setup_4ecmp.sh` | `containerlab deploy`, cấu hình IP, ECMP, routing, forwarding |
| `ctn_gd5_check_4ecmp.sh` | Kiểm tra các node, route, ip_forward, D loopback và ping |
| `ctn_gd5_policy.sh` | Thay đổi **chỉ trên R1 của lab GD5**: L3/L4/custom |
| `ctn_gd5_probe_4ecmp.py` | Phát UDP, bắt gói trên R1 và D, Bayesian EIG/Random, kiểm thử holdout |
| `ctn_gd5_repeat_4ecmp.sh` | Chạy nhiều cặp EIG/Random, lưu riêng theo profile/seed |
| `ctn_gd5_analyze_4ecmp.py` | Tổng hợp CSV, độ đúng MAP, thống kê paired, loss holdout, vẽ biểu đồ nếu có matplotlib |
| `ctn_gd5_test_model.py` | Test offline cho likelihood, entropy, EIG |

## 2. IP và logic

```text
                        10.0.12.0/30       10.0.24.0/30
                   +---- R2 -------------------+
                   |     10.0.13.0/30       10.0.34.0/30
                   +---- R3 -------------------+
 S 10.0.1.2 ------ R1                         D lo 10.0.99.2/32
                   +---- R4 -------------------+
                   |     10.0.14.0/30       10.0.44.0/30
                   +---- R5 -------------------+
                         10.0.15.0/30       10.0.54.0/30
```

- R1: `eth1` hướng S; `eth2`, `eth3`, `eth4`, `eth5` hướng R2, R3, R4, R5.
- D: `eth1`, `eth2`, `eth3`, `eth4` hướng R2, R3, R4, R5.
- Tất cả nhánh có cùng `weight 1` trong **một** route của R1 đến `10.0.99.2/32`.
- `eth0` do Containerlab quản lý; KHÔNG dùng để đo ECMP.
- D có route trở về S qua R2. Đây là đường về cố định, không phải ECMP ngược. `rp_filter=0` để tránh từ chối các flow bất đối xứng.

## 3. Chuẩn bị Ubuntu

Cần có Docker và Containerlab như giai đoạn 4, Ubuntu host có đủ dung lượng cho thêm 7 container. Đóng các chương trình không cần thiết nếu RAM VM ít. Không cần cài Python hay tcpdump vào bên trong container vì Python dùng `nsenter` vào network namespace từ host.

```bash
sudo apt update
sudo apt install -y python3 tcpdump iproute2 util-linux unzip
# TUY CHON de ve bieu do:
sudo apt install -y python3-matplotlib
```

Tệp `ctn-gd5-4ecmp.clab.yml` dùng `ghcr.io/srl-labs/network-multitool:latest` (cần khả năng pull từ registry lần đầu). Với thesis, nên ghi lại **digest image thực tế** sau deploy để cố định môi trường, vì `latest` có thể thay đổi theo thời gian:

```bash
sudo docker image inspect ghcr.io/srl-labs/network-multitool:latest --format '{{json .RepoDigests}}'
uname -r
containerlab version
```

Nếu không truy cập được registry, cần chọn image Linux khác có lệnh `ip` và `ping`; không tùy tiện thay image khi đang so sánh các run.

## 4. Giải nén và chạy — các lệnh COPY NGUYÊN KHỐI

Giả sử đã tải ZIP vào `~/Downloads`:

```bash
cd ~/Downloads
unzip CTN_Giai_doan_5_4ECMP.zip
cd CTN_Giai_doan_5_4ECMP
ls -l
```

**Không copy file script sang thư mục GD4:** giữ riêng toàn bộ nội dung, không gây trùng tên và không đổi dữ liệu cũ.

### A. Dựng lab bốn nhánh

```bash
sudo bash ./ctn_gd5_setup_4ecmp.sh
```

Script kiểm tra ngay sau khi cấu hình. Nếu gặp lỗi ở image pull, sysctl, route hoặc ping, dừng và gửi ảnh terminal. Script có thể chạy lại nếu cùng lab đã được deploy (thao tác đặt địa chỉ/route sử dụng `replace`).

Kiểm tra độc lập:

```bash
sudo bash ./ctn_gd5_check_4ecmp.sh
sudo docker exec clab-ctn-ecmp4-r1 ip -4 route show 10.0.99.2/32
sudo docker exec clab-ctn-ecmp4-d ip -4 -br addr
```

**Phải thấy chính xác bốn `nexthop` (via `.12.2`, `.13.2`, `.14.2`, `.15.2`) và D có `lo 10.0.99.2/32`.** `ip route get 10.0.99.2` có thể chỉ hiển thị **một** lựa chọn egress trong một lần tra cứu; đó KHÔNG phải bằng chứng R1 chỉ có một next-hop. Dùng `ip route show` để xem đầy đủ.

### B. Baseline L3 — kiểm soát âm

```bash
sudo bash ./ctn_gd5_repeat_4ecmp.sh l3 3 36
sudo chown -R "$USER":"$USER" results_gd5_l3_4ecmp
python3 ./ctn_gd5_analyze_4ecmp.py --input results_gd5_l3_4ecmp
```

Với source IP `10.0.1.2` và đích `10.0.99.2` cố định, thay port không nên đổi nhánh trong thí nghiệm L3 (nếu không đổi các trường khác được hash sử dụng). Không yêu cầu phải quan sát cả bốn nhánh ở profile này.

### C. Baseline L4 — kiểm soát dương

```bash
sudo bash ./ctn_gd5_repeat_4ecmp.sh l4 3 36
sudo chown -R "$USER":"$USER" results_gd5_l4_4ecmp
python3 ./ctn_gd5_analyze_4ecmp.py --input results_gd5_l4_4ecmp
```

Với 36 training probe và 36 holdout probe/lượt, thường kỳ vọng sẽ thấy nhiều nhánh khi thay port. **Không được khẳng định bốn nhánh xuất hiện đều ở từng lượt**; tính phân phối cần được đo thống kê và phụ thuộc kernel/seed.

### D. Custom hash — phân biệt trường ảnh hưởng

Cần kernel hỗ trợ `fib_multipath_hash_policy=3` và sysctl `fib_multipath_hash_fields`. Lệnh sẽ thất bại nếu không hỗ trợ; hãy dừng ở profile đó, đừng sửa sysctl của Ubuntu host.

```bash
sudo bash ./ctn_gd5_repeat_4ecmp.sh sport 3 36
sudo chown -R "$USER":"$USER" results_gd5_sport_4ecmp
python3 ./ctn_gd5_analyze_4ecmp.py --input results_gd5_sport_4ecmp

sudo bash ./ctn_gd5_repeat_4ecmp.sh dport 3 36
sudo chown -R "$USER":"$USER" results_gd5_dport_4ecmp
python3 ./ctn_gd5_analyze_4ecmp.py --input results_gd5_dport_4ecmp

sudo bash ./ctn_gd5_repeat_4ecmp.sh both 3 36
sudo chown -R "$USER":"$USER" results_gd5_both_4ecmp
python3 ./ctn_gd5_analyze_4ecmp.py --input results_gd5_both_4ecmp
```

Bitmask cụ thể của nghiên cứu (các giá trị là số **thập phân**, không phải dạng `0x` khi ghi sysctl):

| Profile | policy | fields | Hex | Thành phần hash |
|---|---:|---:|---:|---|
| l3 | 0 | không cần | — | L3 |
| l4 | 1 | không cần | — | Standard 5-tuple |
| sport | 3 | 23 | 0x17 | srcIP + dstIP + protocol + source port |
| dport | 3 | 39 | 0x27 | srcIP + dstIP + protocol + destination port |
| both | 3 | 55 | 0x37 | srcIP + dstIP + protocol + cả hai port |

**Lưu ý:** `fib_multipath_hash_fields` có thể vẫn giữ giá trị từ profile custom trước đó khi `policy=0/1`, nhưng chỉ có hiệu lực khi `policy=3`.

### E. Tăng độ tin cậy (chỉ sau khi cả 5 profile × 3 lượt chạy đạt)

Để chạy 30 lượt profile L4 mới và không ghi đè run cũ, đổi tên thư mục kết quả L4 3 lượt trước:

```bash
mv results_gd5_l4_4ecmp results_gd5_l4_4ecmp_pilot3
sudo bash ./ctn_gd5_repeat_4ecmp.sh l4 30 36
sudo chown -R "$USER":"$USER" results_gd5_l4_4ecmp
python3 ./ctn_gd5_analyze_4ecmp.py --input results_gd5_l4_4ecmp
```

Lặp tương tự cho `l3`, `sport`, `dport`, `both` nếu tài nguyên/thời gian cho phép. 30 lượt là khuyến nghị thực nghiệm thực dụng, KHÔNG phải tiêu chuẩn thống kê bảo đảm. Các seed trong script làm thay đổi việc chọn probe, **không** độc lập thay đổi seed bí mật của Linux kernel; nhiều lượt trên cùng VM vẫn có tính phụ thuộc cấu hình. Cần ghi rõ trong báo cáo.

**Quan trọng:** script cố ý **không ghi đè** `summary.json`; nếu muốn chạy lại một lượt lỗi, kiểm tra và chủ động di chuyển thư mục lượt đó (thay vì xóa tùy tiện dữ liệu).

### F. Khôi phục policy ở lab GD5 và dừng lab khi cần

```bash
sudo bash ./ctn_gd5_policy.sh l3
sudo containerlab destroy -t ctn-gd5-4ecmp.clab.yml
```

`destroy` chỉ áp dụng lab **`ctn-ecmp4`**, không tác động lab `ctn-ecmp` trước đó (miễn là dùng đúng `-t`). Kết quả CSV lưu ở thư mục `results_gd5_*` trên host, nên sao lưu chúng ra chỗ khác trước khi dọn lab.

## 5. Cơ chế của script Bayesian: rõ ràng về mức độ mô hình hóa

Có bốn giả thuyết:

- `H_L3`: chỉ L3, thay port không ảnh hưởng.
- `H_SPORT`: source port ảnh hưởng hash, destination port không.
- `H_DPORT`: destination port ảnh hưởng hash, source port không.
- `H_BOTH`: cả hai port ảnh hưởng hash.

Tại mỗi bước, ta chọn can thiệp `sport` / `dport` / `both` (các giá trị port cụ thể được lấy ngẫu nhiên, không trùng training), phát UDP từ S, bắt trên `R1` **hướng ra** và `D` **hướng vào**, ghép theo IP/port và so sánh nhánh tương ứng. Nếu thiếu hoặc cặp interface không khớp, bước đo được đánh dấu `MISSING`/`MISMATCH`, **không cập nhật posterior**.

Nếu biến đổi một trường được giả thuyết coi là liên quan, mô hình giả định `P(switch)=0.75` (bốn next-hop cân bằng). Nếu trường không liên quan thì giả định `P(switch)=0.01` như xác suất nhiễu nhỏ. Khi switch, ba egress còn lại có xác suất bằng nhau `0.75/3`. Khi không switch, egress vẫn là baseline. Đây là likelihood minh họa, **không mô phỏng thuật toán hash xác định của kernel**.

Công thức EIG:

```text
EIG(a) = H(Y | data, action=a)
       - sum_h posterior(h) H(Y | h, action=a)
```

trong đó Y có **4 loại egress**. Bộ thăm dò chọn **nhóm can thiệp** có EIG cao nhất, chứ **không** tối ưu hóa riêng mọi cặp số port. Chạy Random với cùng seed và cùng ngân sách để làm baseline đối chứng.

Kết thúc training, chương trình cố định posterior; sau đó phát **holdout mới**, không cập nhật posterior, nhằm đo log-loss dự đoán sự kiện `switch/no-switch`. Cả hai phương pháp có lịch holdout giống nhau theo seed và không dùng kết quả holdout để chọn probe.

## 6. Dữ liệu cần đọc và tiêu chí hoàn thành

Ví dụ cây thư mục:

```text
results_gd5_l4_4ecmp/
  seed_001/
    eig/
      baseline.json
      metadata.json
      observations.csv
      holdout.csv
      summary.json
      tcpdump_router.log
      tcpdump_destination.log
    random/
      ...
  seed_002/
  seed_003/
  audit_gd5.csv
  entropy_gd5.png            # có nếu đã cài matplotlib
```

`baseline.json`: ba gói trùng 5-tuple phải đi cùng một R1 egress và tới đúng D ingress (nếu kernel per-flow và không đổi topology). `observations.csv`: từng probe và posterior cập nhật. `holdout.csv`: phép kiểm ngoài mẫu; log-loss thấp hơn thường cho thấy dự đoán xác suất sự kiện switch hợp lý hơn. `metadata.json`: hash policy, fields, cấu hình hash seed (nếu kernel hỗ trợ), kernel version, IP/route, thời điểm, checksum topology YAML.

Tiêu chí tối thiểu cho phần 5A/5B:

1. `ctn_gd5_check_4ecmp.sh` PASS, đầy đủ 4 next-hop trong **một route**.
2. Baseline 3/3 ổn định, R1 egress khớp chính xác cổng vào D.
3. `n_observed_valid == n_probes` (hoặc ghi nhận và xử lý rõ missing trước khi đánh giá).
4. L3: thay mỗi port nhưng không đổi đường; L4: quan sát được nhiều đường với nhiều flow.
5. Custom profile: tỉ lệ chuyển nhánh của field liên quan khác đáng kể field không liên quan.
6. Bayesian MAP phù hợp ground truth của các profile; nếu không, **phân tích lỗi mô hình** thay vì ép về kết luận mong muốn.
7. So sánh EIG–Random theo paired seed, báo cả tỷ lệ đạt entropy và **độ đúng MAP**, **holdout log-loss**, **mất gói**, số probe, số đường phát hiện.
8. Trước khi kết luận, kiểm tra độ nhạy với P_switch và lưu các tình huống dự đoán sai; kiểm định khoảng tin cậy khi đủ số lượt.

**Phân tích thống kê:** `ctn_gd5_analyze_4ecmp.py` báo khác biệt số probe có tính censoring `budget+1` cho run không hội tụ, tránh lỗi lấy trung vị **chỉ các run đã đạt**. Với ≥2 cặp có bootstrap CI 95% trên **trung bình chênh lệch paired** (mang tính khám phá khi mẫu ít, không được trình bày như kết luận chắc chắn).

Không so sánh trực tiếp độ dốc entropy GD4 với GD5 để tuyên bố thuật toán mở rộng tốt hơn, vì likelihood (0.5 và 0.75) và số outcome khác nhau. Cần so sánh bằng metric chung dựa trên ground truth và holdout.

## 7. Nếu báo lỗi

- **Image pull failed**: mạng/registry Docker bị chặn; cần xem `sudo docker pull ghcr.io/srl-labs/network-multitool:latest`.
- **No such container**: chưa deploy đúng lab hoặc tên container sai; chạy `sudo containerlab inspect -t ctn-gd5-4ecmp.clab.yml`.
- **RTNETLINK answers...**: kiểm tra `ip -br addr` trên node được báo và liên kết `ip -4 route show`; không xóa mạng cũ.
- **`tcpdump` MISSING**: kiểm tra `tcpdump_router.log`, `tcpdump_destination.log`, sysctl ip_forward, rp_filter và route; không dùng dữ liệu missing để kết luận.
- **Custom sysctl not supported**: ghi rõ kernel/phiên bản, bỏ profile không được hỗ trợ; không sửa sysctl host.
- **`ip route get` chỉ có một `dev`**: điều này có thể bình thường; kiểm tra lại `ip route show 10.0.99.2/32`.
- **`File exists` output**: do cơ chế chống ghi đè có chủ đích. Di chuyển thư mục kết quả chưa hoàn chỉnh đến tên sao lưu trước khi thử lại.

## 8. Tham khảo và vai trò mỗi nguồn

1. Linux kernel IPv4 multipath hash policies and field mask: https://docs.kernel.org/networking/ip-sysctl.html
2. Containerlab topology specification / Linux kind: https://containerlab.dev/manual/topo-def-file/ and https://containerlab.dev/manual/kinds/linux/
3. Containerlab node `exec`, `sysctls`, CPU/memory: https://containerlab.dev/manual/nodes/
4. RFC 2992, *Analysis of an Equal-Cost Multi-Path Algorithm*: https://www.rfc-editor.org/info/rfc2992/
5. Augustin et al. 2006, *Avoiding Traceroute Anomalies with Paris Traceroute*: https://conferences.sigcomm.org/imc/2006/papers/p15-augustin.pdf
6. Nghiên cứu MDA INFOCOM 2009, *Failure Control in Multipath Route Tracing*: https://ieeexplore.ieee.org/abstract/document/5062055
7. SIGCOMM 2025 *Discovering Millions of New Nodes and Links ... BayMuDA*: https://doi.org/10.1145/3718958.3750534
8. Reddit operator comments on L3/L4 hash and captures (community experience; not normative): https://www.reddit.com/r/networking/comments/12xuwnv/
9. Network MultiTool image used in Containerlab: https://github.com/srl-labs/network-multitool

Những tài liệu về MDA/BayMuDA chủ yếu giải bài toán phát hiện đa đường, không trực tiếp xác thực EIG-based hash-field inference của bộ mã này; chúng được trích làm cơ sở phương pháp và đối chiếu thiết kế thử nghiệm, không được trình bày như bài báo đã chứng minh tính đúng đắn của mã CTN.
