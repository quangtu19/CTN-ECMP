# Suy luận vai trò của các trường cổng trong ECMP trên Linux

Đồ án CTN · Trường Điện – Điện tử, Đại học Bách khoa Hà Nội

Với cùng cặp địa chỉ IP và giao thức UDP, việc thay cổng nguồn hoặc cổng đích có làm thay đổi giao diện ra tại R1? Bộ đo đối chiếu đường đi tại R1 và máy nhận, cập nhật xác suất các giả thuyết bằng Bayes và dùng độ lợi thông tin kỳ vọng (EIG) để chọn luồng tiếp theo.

**Bắt đầu với [G7](G7/00_DOC_TRUOC.md)** để xem kết quả TN01, TN03 và TN04. Dùng [G6 V6.1](G6/README_CHAY_NGAY.md) cho TN02. Hai bộ chạy độc lập. Hướng dẫn tải lên GitHub nằm trong [WINDOWS.md](WINDOWS.md).

## Đọc kết quả mà không dựng mạng

Mở terminal tại thư mục chứa README này. Trên Ubuntu có Python 3, chạy

```bash
python3 -B G7/chay_g7.py xem
python3 -B G7/chay_g7.py kiem-tra
```

Lệnh đầu in bảng kết quả đã lưu. Lệnh sau kiểm tra mã, dữ liệu và quyết định TN03. Trên Windows có Python 3, dùng `py -3 -X utf8 G7/chay_g7.py xem` để đọc bảng. Các bước kiểm thử đầy đủ và đo gói tin chạy trên Linux.

Ở mốc 8 gói thăm dò TN01, EIG nhận diện đúng 233/240 điều kiện, Sequential 226/240 và Random 216/240. Đây là một mốc đánh giá trong chuỗi 32 gói thăm dò. Xem [bảng tổng hợp](G7/02_KET_QUA/tong_hop.csv).

## Bản đồ mã nguồn

| Thư mục | Nội dung | Điểm bắt đầu |
|---|---|---|
| G1 | Dựng mạng hai nhánh bằng FRR và Containerlab, cấu hình và đo UDP | [Hướng dẫn](G1/README.md) |
| G2 | Thử riêng cổng nguồn và cổng đích theo chính sách L3, L4 | [Bộ 2B](G2/README.md) |
| G3 | Thí nghiệm có kiểm soát và đối chiếu gói | [Quy trình](G3/README_GiaiDoan3.md) |
| G4 | Nguyên mẫu EIG trên hai nhánh, kèm bộ lặp và tổng hợp v2 | [Hướng dẫn](G4/README.md) |
| G5 | Mạng bốn nhánh và đối chứng theo cấu hình băm | [Hướng dẫn](G5/README_GIAI_DOAN_5.md) |
| G6 | TN02, nhận diện trạng thái sau bảo trì | [Giao thức đo](G6/PROTOCOL.md) |
| G7 | Bản V3 với CT10, mã đối chứng FIX1, bảng điểm và nhật ký | [Chương trình chính](G7/chay_g7.py) |

Trong các hướng dẫn gốc, thay đường dẫn giải nén cũ bằng thư mục G tương ứng. G1 đã có các tệp G2B và G3 giống hệt bản riêng, nên có thể chạy chúng ngay trong G1. Không cần chạy tuần tự cả bảy giai đoạn để xem kết quả.

## Kiểm thử trên Linux

Chạy tại thư mục gốc. Các lệnh dưới đây không dựng mạng.

```bash
(cd G4 && python3 -B test_eig.py)
(cd G5 && python3 -B ctn_gd5_test_model.py)
bash G6/00_CHECK_OFFLINE.sh
bash G7/01_CHAY/CTN_GD7_EIG_TOI_UU_V3/00_OFFLINE.sh
```

Để đo mới, dùng máy ảo Ubuntu riêng có Docker, Containerlab, iproute2, util-linux, tcpdump, Python 3 và kernel hỗ trợ các tùy chọn ECMP. Cài thêm matplotlib nếu cần dựng đồ thị. Các lệnh sau dùng quyền quản trị và thay đổi cấu hình lab. Chọn một lab mỗi lần.

**G7, chạy thử một lượt**

```bash
cd G7
sudo bash 01_CHAY/CTN_GD7_EIG_TOI_UU_V3/setup_lab.sh
sudo python3 -B chay_g7.py demo
```

**G6, chạy pilot từ thư mục gốc**

```bash
cd G6
sudo bash 01_SETUP_LAB.sh
bash RUN_STAGE.sh pilot
```

Kiểm tra pilot trước khi đo diện rộng. Đọc hướng dẫn G6 để chạy các chiến dịch và hiệu chỉnh ngưỡng.

## Dữ liệu đi kèm và giới hạn

- G7 giữ nguyên toàn bộ bản phát hành, gồm 240 lượt FIX1 và 16 cặp CT10. Không sửa trực tiếp các tệp có tên trong SHA256SUMS.txt nếu cần đối chiếu bản gốc.
- [TN01](G7/02_KET_QUA/TN01) chứa bảng điểm nhận diện. [TN03](G7/02_KET_QUA/TN03) lưu đánh giá nhiễu. [TN04](G7/02_KET_QUA/TN04) lưu thời gian toàn lượt. G7 không chứa nhật ký từng gói của toàn bộ tập phát triển TN03.
- [G6 initial](evidence/G6/initial) và [G6 recheck](evidence/G6/recheck) giữ các bảng tổng hợp và kiểm tra pilot từ hai gói đầu ra riêng biệt. Bản kiểm tra lại ghi nhận 9/9 lượt hợp lệ. Không dùng pilot thay cho kết quả chính thức TN02. Bộ tải lên ban đầu chỉ có 2 thư mục lượt main, 1 calibration và 1 ood. Muốn đối chiếu toàn bộ bảng TN02 cần thêm kho dữ liệu gốc đầy đủ.
- Đã bỏ thư mục Containerlab tự sinh, khóa TLS, bản sao cấu hình cũ, cache và tệp bắt gói thử G1–G5. Các tệp cấu hình dùng để dựng lab vẫn được giữ lại.
