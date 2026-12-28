# CTN - Giai đoạn 4 - Bộ kiểm định v2 (không trùng tên)

Gói ZIP này **không có** `phase4.py`, `analyze.py` hoặc `README.md`; không thay thế file cũ. Hai script có tên khác nhau:

- `ctn_gd4_repeat_2ecmp.sh`: chạy các lượt EIG và RANDOM theo seed.
- `ctn_gd4_aggregate_2ecmp.py`: tổng hợp và đối chiếu kết quả.
- `HUONG_DAN_BO_SUNG_GD4.md`: tài liệu này.

## 1. Giải nén ngay bên trong thư mục dự án cũ

```bash
cd ~/Downloads/CTN_Giai_doan_4
unzip ~/Downloads/CTN_GD4_Bo_sung_v2.zip
```

Lúc này cấu trúc sẽ là:

```text
CTN_Giai_doan_4/
├── phase4.py                     # GIỮ NGUYÊN
├── analyze.py                    # GIỮ NGUYÊN
├── README.md                     # GIỮ NGUYÊN
├── results-phase4/               # GIỮ NGUYÊN
└── CTN_GD4_Bo_sung_v2/
    ├── ctn_gd4_repeat_2ecmp.sh
    ├── ctn_gd4_aggregate_2ecmp.py
    └── HUONG_DAN_BO_SUNG_GD4.md
```

## 2. Chạy kiểm tra 3 lượt mỗi phương pháp

Bảo đảm biến `$S` và `$R` vẫn có giá trị hợp lệ và đích ECMP là loopback `10.0.99.2`.

```bash
cd ~/Downloads/CTN_Giai_doan_4
bash CTN_GD4_Bo_sung_v2/ctn_gd4_repeat_2ecmp.sh "$S" "$R" 10.0.99.2 3
sudo chown -R "$(id -u):$(id -g)" results-phase4-repeat
python3 CTN_GD4_Bo_sung_v2/ctn_gd4_aggregate_2ecmp.py --input results-phase4-repeat
```

Script dùng mặc định `eth2` và `eth3` của router ECMP, 24 probe cho mỗi lượt, đúng với topology hai nhánh đã quan sát trước đó. Nó tạo riêng `results-phase4-repeat`, không ghi đè `results-phase4` cũ.

## 3. Mở rộng lên 30 lượt

```bash
bash CTN_GD4_Bo_sung_v2/ctn_gd4_repeat_2ecmp.sh "$S" "$R" 10.0.99.2 30
sudo chown -R "$(id -u):$(id -g)" results-phase4-repeat
python3 CTN_GD4_Bo_sung_v2/ctn_gd4_aggregate_2ecmp.py --input results-phase4-repeat
```

Lệnh chạy lặp sẽ bỏ qua một lượt đã có `summary.json`; **kiểm tra lượt chạy dở** trước khi chạy lại. Số lượt lớn là số seed; seed chỉ điều khiển chọn ứng viên probe trong Python, không đổi Linux ECMP hash seed.

## 4. Giới hạn khoa học

Phân tích entropy đánh giá sự hội tụ *bên trong mô hình* chứ chưa tự chứng minh đúng quy tắc hash. Chỉ dùng `MAP dung so voi policy` như chỉ báo sơ bộ vì `policy=1` (hash L4) không đồng nghĩa chắc chắn với riêng giả thuyết `H_BOTH`. Để kết luận, phải đối chiếu với ground truth, dữ liệu gói và phép thử độc lập.
