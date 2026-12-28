# CTN GD6 V6.1 — Bộ chạy đầy đủ trên Ubuntu

## 1. Bạn nhận được gì?

Bộ chạy độc lập cho lab `ctn-ecmp6v6` gồm 7 container/9 data-plane links. Không truy cập hay sửa các lab `ctn-ecmp`, `ctn-ecmp4`, `ctn-ecmp6` cũ. Kế thừa bộ phát UDP/capture đã đối chiếu với dữ liệu V5, thêm:

- Bốn phương pháp: Random, Round-robin phân tầng, lịch cố định theo mô hình/prior, EIG thích ứng.
- Cùng catalog, holdout và budget 2/4/8/12; đổi thứ tự phương pháp theo bốn hoán vị vòng.
- Hash seed có kiểm soát; ba seed môi trường được chọn trước.
- Trạng thái ngoài mô hình; hiệu chuẩn và kiểm tra độc lập quy tắc từ chối.
- Chạy lại lựa chọn khi đổi epsilon/prior; thử che quan sát có kiểm soát.
- Mapping 12 tập x 256 flow; raw audit, replay chọn probe/posterior, CI ghép cặp, đường tham chiếu biết trạng thái.
- Lưu phiên bản code/config, môi trường, mọi probe, trạng thái route và sự cố.
- Công cụ kiểm tra lại V5, không sửa dữ liệu V5.

**Đã kiểm thử offline, chưa thực thi Docker/Containerlab và packet thật trên VM của bạn.** Simulator chỉ để kiểm tra phần mềm, không được dùng làm số liệu thesis. Chạy pilot thật là bước bắt buộc trước campaign chính.

## 2. Bắt đầu bằng các lệnh này

Giải nén ZIP vào `~/Downloads` (nếu thư mục đã tồn tại, giải nén vào nơi mới; không ghi đè bản đã chạy).

```bash
cd ~/Downloads/CTN_GD6_V6_FULL
bash 00_CHECK_OFFLINE.sh
```

Nếu thiếu công cụ trên Ubuntu:

```bash
sudo apt update
sudo apt install -y python3 python3-matplotlib tcpdump iproute2 util-linux unzip
```

Docker và Containerlab dùng bản đã cài từ dự án. Không tự nâng cấp kernel/Containerlab giữa chiến dịch. Bộ dùng image `ghcr.io/srl-labs/network-multitool:latest` lúc deploy đầu tiên; digest thực tế được ghi trong Docker inspect mỗi run. Giữ cùng image trong toàn chiến dịch. Khi tái lập trên máy khác, thay image bằng digest đã ghi và tạo một bản package/manifest mới.

```bash
sudo bash 01_SETUP_LAB.sh
bash RUN_STAGE.sh pilot
```

`01_SETUP_LAB.sh` chỉ cấu hình lab V6. Nếu V6 đã có đủ node đang chạy, nó áp lại cấu hình chuẩn; không gọi setup khi một campaign đang chạy. Nếu V6 còn node dừng, khởi động lại đúng các node V6 trước khi chạy setup. Không xóa lab cũ.

Kết quả mặc định nằm ở:

```text
~/Downloads/CTN_GD6_V6_OUTPUT/
  pilot/
  pilot_analysis_<UTC>/
```

Pilot gồm 9 run x 296 UDP probe = 2.664 probe. Kiểm tra `audit_summary.json`: planned=9, valid=9, issues=[] và synthetic=false. `integrity_issues.csv` trống nghĩa không có lỗi audit. Nếu có lỗi, runner dừng, không tự bỏ dữ liệu.

## 3. Chạy lần lượt toàn bộ quá trình

Sau pilot PASS:

```bash
bash RUN_STAGE.sh main
bash RUN_STAGE.sh extended_states
bash RUN_STAGE.sh mapping
bash RUN_STAGE.sh calibration
bash RUN_STAGE.sh ood
bash RUN_STAGE.sh negative_control
bash RUN_STAGE.sh sensitivity
bash RUN_STAGE.sh missing_observation
```

Hoặc chạy toàn bộ theo thứ tự, tự dừng khi có lỗi:

```bash
bash RUN_ALL.sh
```

Lệnh `RUN_ALL.sh` yêu cầu đã setup lab. Nó kiểm thử offline lại rồi tiếp tục các run còn thiếu; dữ liệu hoàn thành chỉ được bỏ qua sau khi audit đầy đủ và config/code khớp.

| Campaign | Run | UDP probe | Mục đích |
|---|---:|---:|---|
| pilot | 9 | 2.664 | Kiểm thử end-to-end thật |
| main | 90 | 26.640 | Ba trạng thái equal4/weighted4/remove_eth3; 3 hash seed x 10 flow seed |
| extended_states | 90 | 26.640 | Thêm remove_eth2/eth4/eth5 |
| mapping | 12 | 12.288 | 3 hash seed x 4 bộ flow; bốn trạng thái liên tiếp |
| calibration | 90 | 26.640 | Hiệu chuẩn ngưỡng trên sáu trạng thái hợp lệ |
| ood | 120 | 35.520 | Bốn trạng thái ngoài mô hình |
| negative_control | 90 | 26.640 | Đo từ chối nhầm và tự tin sai trên seed kiểm tra riêng |
| sensitivity | 240 | 71.040 | 4 epsilon x 2 prior; lựa chọn probe được chạy lại |
| missing_observation | 90 | 26.640 | Tỷ lệ che quan sát 0/10/25%; vẫn ghi dữ liệu packet gốc |
| Tổng | 831 | 254.712 | Không gồm việc chạy lại run lỗi |

**Toàn bộ có thể kéo dài nhiều giờ.** Đo thời gian pilot trên máy bạn trước khi ước lượng. Không chạy workload hoặc script đổi route cùng lúc. Không ngủ/hibernate VM trong khi đo. Nếu RAM thiếu do nhiều lab cũ còn hoạt động, dừng các workload/lab không dùng bằng cách bạn đang quản lý; package không tự tắt chúng.

Muốn chọn nơi lưu khác:

```bash
bash RUN_STAGE.sh pilot "$HOME/Downloads/CTN_V6_RESULT_NEW"
```

Tất cả stage sau phải dùng cùng đường dẫn đó để tìm thresholds.

## 4. Chạy ngắn và tiếp tục sau

Chạy ba run đầu của main:

```bash
sudo python3 ctn_v6.py run main \
  --output "$HOME/Downloads/CTN_GD6_V6_OUTPUT/main" --limit 3
```

Tiếp tục toàn bộ main:

```bash
bash RUN_STAGE.sh main
```

`--limit` là số vị trí đầu trong kế hoạch, không phải số run mới. Phân tích chính chỉ được tạo khi toàn campaign đầy đủ. Một lần chạy `--limit` chưa hoàn thành toàn campaign sẽ khiến `analyze` ghi audit rồi báo chưa đủ; đây là chủ đích.

Ctrl+C gửi SIGINT: runner cố khôi phục route/seed/policy trước run và giữ dữ liệu FAILED. Mất điện/SIGKILL không bảo đảm chạy được finally. Khi mở lại VM:

1. Bật Docker và các container V6; chạy setup nếu cần.
2. Kiểm tra `sudo python3 ctn_v6.py check`.
3. Di chuyển CHỈ thư mục run bị lỗi ra ngoài thư mục campaign (giữ bản lỗi làm bằng chứng), không xóa.
4. Chạy lại đúng campaign. Các run hoàn thành được audit và bỏ qua.

Ví dụ với tên run thật được in trong lỗi:

```bash
mkdir -p ~/Downloads/CTN_GD6_V6_INTERRUPTED
mv ~/Downloads/CTN_GD6_V6_OUTPUT/main/TEN_RUN_BI_LOI \
   ~/Downloads/CTN_GD6_V6_INTERRUPTED/
bash RUN_STAGE.sh main
```

Không di chuyển `campaign.json`. Không sửa config/code giữa chiến dịch; nếu cần thay đổi, dùng package phiên bản mới và output mới.

Nếu cần khôi phục khẩn cấp khi runner đã dừng:

```bash
sudo bash RESTORE_V6.sh
```

Lệnh khẩn cấp đặt equal4/L4/hash_seed=12345; không có nghĩa phục hồi snapshot trước sự cố. Runner bình thường tự phục hồi next-hop/trọng số, hash seed và policy đã lưu trước run.

## 5. Cách đọc kết quả

Mỗi thư mục analysis có:

- `audit_summary.json`: planned/valid/issues/synthetic.
- `scores.csv`: từng phương pháp, từng budget, từng run; score được tính lại từ quan sát.
- `metric_summary.csv`: trung bình loss, Brier, accuracy, confidence, số quan sát, thời gian và oracle.
- `paired_differences.csv`: đối chứng trừ EIG theo cặp.
- `paired_ci.csv`: trung bình chênh lệch và bootstrap CI mô tả 95%.
- `cost.csv`: baseline/sanity/training/holdout/tổng packet.
- `loss_*.png`: bốn phương pháp và tham chiếu biết trạng thái.
- `delta_*.png`: chênh lệch ghép cặp có CI.
- `mapping.csv`, `mapping_summary.json`, `remapping.png`: khi chạy mapping.

Delta dương nghĩa EIG có loss thấp hơn đối chứng. Không so sánh độ cao giữa các hình có trục Y khác nhau bằng mắt. Budget là số training probe phát sau thay đổi, không phải tổng chi phí. Mỗi run fixed gồm 120 baseline + 32 sanity + 48 training + 96 holdout = 296 probe.

Mean elapsed_s đo thời gian từ trước training đến prefix, bao gồm gọi Python/capture/tính toán; không phải RTT hay thời gian hội tụ routing. Không thể dùng nó như benchmark hiệu năng router.

Oracle chỉ là mô hình biết trạng thái thật, không biết hàm hash cụ thể. Loss oracle dương không chứng minh mất gói. Hãy đọc `PROTOCOL.md` trước khi viết kết luận.

## 6. Hiệu chuẩn từ chối và kiểm tra OOD

`RUN_STAGE.sh calibration` tạo `thresholds.json` một lần. Sau đó ood/negative_control tự gọi assess nếu thresholds có sẵn. Đọc:

```text
.../ood_decisions_<UTC>/decision_summary.csv
.../negative_control_decisions_<UTC>/decision_summary.csv
```

Ba quyết định: REJECT_MODEL / ABSTAIN / IDENTIFY. Ngưỡng dựa trên mean prequential surprisal, hiệu chuẩn trên seed riêng. Nó là kiểm tra thực nghiệm, không bảo đảm phát hiện mọi trạng thái lạ. Nếu OOD vẫn bị IDENTIFY với confidence cao, đó là kết quả cần báo, không phải lỗi bắt buộc của script.

Nếu đã chạy OOD trước calibration:

```bash
python3 ctn_v6.py assess \
 --input ../CTN_GD6_V6_OUTPUT/ood \
 --thresholds ../CTN_GD6_V6_OUTPUT/thresholds.json \
 --output ../CTN_GD6_V6_OUTPUT/ood_decisions_manual
```

## 7. Kiểm tra lại V5 (không chạy mạng)

```bash
python3 v5_offline/ctn_gd6_v5_analyze.py \
 --gd6-dir "$PWD/v5_offline" \
 --input "$HOME/Downloads/CTN_GD6_V5_RESULTS" \
 --output "$HOME/Downloads/CTN_GD6_V5_RECHECK_NEW"

python3 v5_offline/enrich_v5.py \
 --input "$HOME/Downloads/CTN_GD6_V5_RESULTS" \
 --output "$HOME/Downloads/CTN_GD6_V5_ORACLE_NEW"
```

Lệnh thứ hai kiểm tra raw log fixed-budget, tuple, ingress/egress, replay score bằng audit cũ, thêm oracle. Không gộp V5 với V6 thành cùng chiến dịch vì số phương pháp và hash seed khác nhau.

## 8. Gửi lại dữ liệu để đánh giá

Sau pilot, gửi `pilot_analysis_*` và nếu có lỗi thì gửi cả thư mục run lỗi. Khi hoàn tất:

```bash
python3 ctn_v6.py archive \
 --input "$HOME/Downloads/CTN_GD6_V6_OUTPUT" \
 --output "$HOME/Downloads/CTN_GD6_V6_ALL_DATA.tar.gz"
```

Giữ cả ZIP mã nguồn này, không chỉ ảnh biểu đồ. Bản archive không xóa hoặc thay đổi dữ liệu gốc.

## 9. Mô phỏng kiểm thử — tuyệt đối không dùng làm số liệu thật

```bash
python3 ctn_v6.py run pilot --simulate \
 --output "$HOME/Downloads/CTN_V6_SYNTHETIC_TEST"
python3 ctn_v6.py analyze \
 --input "$HOME/Downloads/CTN_V6_SYNTHETIC_TEST" \
 --output "$HOME/Downloads/CTN_V6_SYNTHETIC_ANALYSIS"
```

Đường dẫn phải chứa SYNTHETIC. Simulator dùng SHA-256 để tạo giá trị hash giả lập, không mô phỏng chính xác Linux. Mọi output được gắn nhãn synthetic; không thể resume dữ liệu đó bằng runner thật.
