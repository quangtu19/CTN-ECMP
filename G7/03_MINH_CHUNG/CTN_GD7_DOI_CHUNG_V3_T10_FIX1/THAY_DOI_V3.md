# Kết quả phản biện và thay đổi V3

## Vấn đề chính được sửa

V1/V2 dùng likelihood theo nhóm và coi các outcome mới là độc lập có điều kiện h. Một số flow có cùng effective key dưới H_SPORT/H_DPORT/H_L3 dù khác 5-tuple. Điều này có thể đếm lặp bằng chứng và làm posterior quá tự tin. V3 chuyển sang latent egress cho từng key, marginalize theo lịch sử và tính EIG trên từng candidate với predictive đó.

Đây là sửa mô hình và thuật toán chọn probe. Vì vậy V3 có mã, protocol, manifest, lab và output riêng. Dữ liệu V1/V2 nếu đã chạy giữ nhãn cũ. Không kết luận lợi ích V3 từ dữ liệu cũ hoặc từ test mô phỏng.

## Những kiểm chứng được bổ sung

- Enumeration độc lập của predictive khi key lặp.
- Enumeration joint probability độc lập so với posterior cập nhật tuần tự.
- Hai biểu diễn mutual information đồng nhất sau khi key lặp.
- Holdout scoring không cập nhật evidence history.
- Baseline khác nhau giữa phương pháp bị audit từ chối.
- Route/hash readback cả trước và sau mỗi phương pháp.
- Capture thứ hai khởi tạo lỗi vẫn đóng capture thứ nhất.
- First-hit có administrative censoring giữ mọi run chưa đạt.
- Confidence threshold đi kèm nhãn đúng/sai tại lần đầu đạt.

## Cách diễn giải các file mới

likelihood_observations.csv ghi prequential training và marginal holdout với probability quan sát, surprisal và số observation trước cùng key dưới ground truth. likelihood_summary.csv ghi residual có cluster bootstrap mô tả. Chúng giúp phát hiện sai mô hình, không phải tối ưu lại epsilon bằng holdout.

probe_efficiency_censored.csv giữ n_not_reached và restricted mean min(T,B). Đối với threshold posterior, có số confident-wrong tại first hit. Đây là phân tích hồi cứu của run fixed-budget. Dữ liệu G6 Adaptive cung cấp thí nghiệm dừng sớm đã chạy theo mô hình cũ và phải báo riêng.

## Phạm vi còn cần kiểm chứng

Random-function vẫn giả định các effective key khác nhau có latent egress độc lập đều, epsilon là tham số contamination đã chọn. Linux là hàm hash xác định trong môi trường ổn định, nên xấp xỉ này cần được kiểm tra trên pool/seed thực tế. Các điều kiện OOD hoặc phân phối không đều vẫn có thể làm posterior sai. Ba hash seed cùng kernel chưa chứng minh generalization.

Môi trường công cụ chưa chạy được sudo do no new privileges. V3 chỉ có test offline và dữ liệu synthetic trong kiểm thử đóng gói. Người dùng cần chạy pilot thật 16 đơn vị trước full, kiểm tra raw audit và likelihood. Đây là bước chưa hoàn thành trong kiểm chứng thực nghiệm G7.
