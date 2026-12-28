# Đưa CTN-ECMP lên GitHub từ Windows Terminal

Dùng PowerShell. Chọn một thư mục mới, ngắn và không nằm trong kho Git khác. Chỉ giải nén gói CTN-ECMP.zip đã lọc. Không tải các ZIP lab gốc lên GitHub vì có khóa TLS của lab.

## 1. Cài công cụ nếu chưa có

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
```

Đóng và mở lại Windows Terminal. Xác thực qua trình duyệt.

```powershell
git --version
gh --version
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
gh auth status
```

## 2. Giải nén và tạo commit đầu tiên

Lưu CTN-ECMP.zip trong Downloads. Nếu đã giải nén thì vào thư mục có README.md và G1 đến G7, bỏ qua khối giải nén.

```powershell
Set-Location $HOME
if (Test-Path .\CTN-ECMP) { throw "Thu muc CTN-ECMP da ton tai. Hay dung thu muc trong." }
tar.exe -xf "$HOME\Downloads\CTN-ECMP.zip"
if ($LASTEXITCODE -ne 0) { throw "Loi giai nen" }
Set-Location .\CTN-ECMP
Get-ChildItem -Force
```

Nếu chưa cấu hình danh tính Git, dùng tên và email đã xác minh hoặc địa chỉ noreply trong GitHub Settings > Emails. Hai lệnh config dưới đây chỉ áp dụng cho kho này.

```powershell
git init -b main
git config user.name (Read-Host "Ten tac gia commit")
git config user.email (Read-Host "Email GitHub")
git add -- .
git diff --cached --shortstat
git ls-files | Select-String '(^|/)(authorized_keys|\.env|\.tls|clab-)|\.(pem|key|pcap|zip)$'
```

Lệnh cuối dự kiến không trả về đường dẫn nào. Nếu có, dừng và kiểm tra trước khi commit. Giữ nguyên .gitattributes để bảo toàn mã kiểm tra của tệp G7 khi chuyển giữa Windows và Linux.

## 3. Tạo kho mới và đẩy code

Đoạn này tạo kho riêng tư mới trên tài khoản GitHub đang đăng nhập. Không tạo trước trên web. Chạy từng lệnh và dừng nếu báo lỗi.

```powershell
git commit -m "CTN ECMP: stages G1-G7, experiments and verification"
gh repo create CTN-ECMP --private --source=. --remote=origin --push
git status
gh repo view --json url --jq .url
```

Nếu đã có kho trống trên GitHub, thay lệnh gh repo create bằng hai lệnh sau. Dán URL HTTPS của kho khi được hỏi.

```powershell
git remote add origin (Read-Host "URL HTTPS cua kho trong")
git push -u origin main
```

## 4. Chốt phiên bản để dẫn trong báo cáo

Sau khi kiểm tra đúng phiên bản, gắn nhãn và lấy đường dẫn cố định.

```powershell
git tag -a v1.0 -m "CTN ECMP report version"
git push origin v1.0
$url = gh repo view --json url --jq .url
"$url/tree/v1.0"
```

Kho riêng tư cần cấp quyền đọc cho người chấm. Thử mở bằng tài khoản có quyền. Khi cập nhật, chỉ thêm đúng các tệp đã kiểm tra, không thêm nguyên thư mục Containerlab sau khi chạy. Nếu thay đổi bản báo cáo cuối, tạo nhãn mới.
