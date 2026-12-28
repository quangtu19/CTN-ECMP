# G7 EIG tối ưu phép tính V2

Đọc [kế hoạch đối chứng likelihood](KE_HOACH_DOI_CHUNG_LIKELIHOOD.md) để chạy bộ so sánh ε trên dữ liệu mới. Gói V2 giữ ε = 0,02 trong các campaign pilot/full chuẩn. Các campaign likelihood có hai nhánh đối chứng và xuất báo cáo riêng.

## Lịch sử phiên bản V1

Đọc TOI_UU_EIG_V1.md trước. Gói phát triển riêng, giữ nguyên Bayes/EIG và không dùng output FIX1 để resume. Code audit dùng reference độc lập. Chưa có acquisition thật của gói tối ưu; không coi số benchmark là số đo mạng. Chạy offline cần67 test cũ và4 test tối ưu qua.

# Gói sửa sự cố T10 FIX1

Dùng THAY_DOI_T10_FIX1.md cho bản sửa khóa. setup/acquisition/recovery dùng cùng lab_lock.py; trước pilot chạy check_sudo_lock.py bằng tài khoản thường sau sudo -v. T09 lịch sử giữ nguyên; T10 chưa đạt, T11–T13 chờ. Dùng output mới và gói này, không sửa/rerun tại chỗ gói T09.

# G7 đối chứng ECMP bản T09

Gói cộng dồn T01–T09 chuẩn bị phép đo Sequential/Random/EIG trên K=2/4. Phần mềm có kiểm thử, nhưng chưa có packet thật G7 được nghiệm thu. Không dùng kết quả synthetic làm kết quả luận văn. Protocol hiện hành tại PROTOCOL.md; công thức tại CO_SO_LY_THUYET_VA_KIEM_CHUNG.md; đối chiếu đề cương tại DOI_CHIEU_DE_CUONG.md. THAY_DOI_* là lịch sử. VALIDATION.md ghi tình trạng bằng chứng.

## Chuẩn bị đường dẫn

Giải nén gói vào thư mục mới, giữ output ngoài thư mục mã. Ví dụ dưới dùng bản T09, thay đường dẫn theo vị trí thực tế. Không chạy đồng thời các phiên bản vì dùng cùng lab ctn-g7-v3 và khóa chung. Không resume campaign phiên bản khác.

    CTN_OLD="$HOME/Downloads/CTN_GD1_DEN_GD6_20261124_085251"
    CTN_G7_CODE="$HOME/Downloads/CTN_GD7_CHAY_MOI/CTN_GD7_EIG_TOI_UU_V1"
    CTN_G7_OUT="$HOME/Downloads/CTN_GD7_CHAY_MOI/OUTPUT_T08"
    cd "$CTN_G7_CODE"

Tài khoản thường chạy offline/audit/analyze; setup/acquisition/recovery cần sudo. Công cụ: Python, Docker, Containerlab, iproute2, tcpdump, nsenter, flock; phân tích hình cần matplotlib. Đường dẫn dữ liệu lịch sử ví dụ tương ứng bộ G1–G6 đã có của người dùng.

## Kiểm tra gói và phần mềm

    bash 00_OFFLINE.sh

Cần PACKAGE PASS; các bộ test lần lượt 18,6,5,14,4,5,3,3,4 bài OK, tổng 62. OFFLINE PASS chỉ là phần mềm. Các test fake router/capture không phải mạng thật.

## Dữ liệu lịch sử

    python3 -B certify_history.py --input "$CTN_OLD" --output "$CTN_G7_OUT/history_certified"

Cần HISTORY CERTIFIED, 6 bảng CSV được đối soát với run gốc, và status input_unchanged=true, v6_runs=831, v6_probes=254712 theo bộ gốc. Báo cáo có protocol gaps của dữ liệu G1–G6, không tự chuyển thành hoàn thành G7 mới. Analyze có đối chứng lịch sử bắt buộc thêm --history-audit "$CTN_G7_OUT/history_certified" cùng --history "$CTN_OLD"; xem THAY_DOI_T09.md.

## Dựng lab rồi pilot

Chỉ làm khi gói hiện hành được verify và có kế hoạch kiểm chứng thật T10. Các lệnh dưới mô tả trình tự hiện có; thay CTN_G7_CODE sang gói cuối khi có phiên mới.

    sudo bash setup_lab.sh
    sudo python3 -B g7.py run pilot --output "$CTN_G7_OUT/pilot"
    python3 -B g7.py audit --input "$CTN_G7_OUT/pilot" --output "$CTN_G7_OUT/pilot_audit"
    python3 -B g7.py analyze --input "$CTN_G7_OUT/pilot" --output "$CTN_G7_OUT/pilot_analysis"

Cần planned=16, valid=16, issues=[], synthetic=false. Audit kỹ thuật không yêu cầu EIG thắng/accuracy cao. Đọc likelihood_observations/check/summary, runtime_breakdown, probe_efficiency_censored, ca suy luận sai và trạng thái restore. Nếu lỗi, giữ output, không chạy full. Nếu đổi mã/mô hình/protocol thì cần output/pilot mới theo ảnh hưởng, không sửa tại chỗ để tiếp tục campaign cũ.

## Full sau nghiệm thu pilot và quyết định mô hình

    sudo python3 -B g7.py run full --output "$CTN_G7_OUT/full"
    python3 -B g7.py audit --input "$CTN_G7_OUT/full" --output "$CTN_G7_OUT/full_audit"
    python3 -B g7.py analyze --input "$CTN_G7_OUT/full" --output "$CTN_G7_OUT/full_analysis"

Full 240 đơn vị, 46800 probe kế hoạch. Cần valid=240, issues=[], synthetic=false. Cùng gói/môi trường và pilot hoàn tất là điều kiện máy kiểm tra; đọc chẩn đoán và quyết định mô hình trước full vẫn là điều kiện khoa học. Chưa có một flag phần mềm tự xác nhận likelihood phù hợp. Không dùng CI mô tả ba seed để cam kết tổng quát.

## Đầu ra và chi phí

scores.csv/summary.csv: tám nhóm K/profile, mọi budget/phương pháp. paired_differences/paired_ci.csv: chênh lệch ghép cặp, CI mô tả; by_hash_seed.csv: từng seed. likelihood_*: chẩn đoán known truth; model_identifiability.csv: phân biệt dưới mô hình/history đại diện. probe_efficiency_censored.csv giữ run không đạt. runtime_breakdown.csv và cost.json phân biệt algorithm/I/O/recording/phase/shared setup/cleanup. Tổng 65 probe/phương pháp, 195/đơn vị; first-hit hồi cứu không phải early stopping đã triển khai.

Nhật ký run: metadata/environment/pools, packets.jsonl, attempts.jsonl, baseline/sanity/training/holdout, histories, route_events, restoration, timing. Run thật thêm capture R1/D và recovery_snapshot. T03 recovery có giới hạn route supported và đúng ID/image/kernel. Metadata CTN-G7-3-T04 là schema phép đo; campaign.code/MANIFEST xác định đúng gói T09.

## Độ nhạy và sự cố

    python3 -B sensitivity.py --run '/duong/dan/run-da-audit' --output '/duong/dan/output-moi'

Lệnh replay fixed-action, không chứng minh alternative EIG đã chọn probe mới. Kế hoạch T07 định trước epsilon/prior và quyết định trước full. Không dùng full holdout để hiệu chỉnh rồi tự kiểm chứng lại trên nó.

Run dở hoặc FAILED làm resume dừng. Giữ dữ liệu và sự cố; không tự xóa/di chuyển run để né audit, không loại run do accuracy thấp. Khi có quyết định chạy lại, giữ bản lỗi riêng và ghi lý do/số lần. Sau SIGKILL/mất điện xem PHUC_HOI_SAU_GIAN_DOAN.md trước setup; setup reset không tương đương restore snapshot. Không dùng recovery --apply khi acquisition/capture cũ chưa dừng.

## Đóng gói

    python3 -B g7.py archive --input "$CTN_G7_OUT" --output "$HOME/Downloads/CTN_GD7_T08_ALL_DATA.tar.gz"

Chọn archive chưa tồn tại, giữ gói mã tương ứng và archive G1–G6. Việc đóng gói không chứng minh thí nghiệm đúng; cần audit/replay và kết luận theo phạm vi. Chưa thể tuyên bố đã hoàn thành phần thực nghiệm G7 khi chỉ có synthetic.
