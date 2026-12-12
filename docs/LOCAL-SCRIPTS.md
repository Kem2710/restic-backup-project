# Chạy web và worker trên Ubuntu

Chạy bằng tài khoản Ubuntu thông thường, tại thư mục project. Các script không
đổi timer backup, không chạy `retention --apply`, không xóa snapshot, database
hay thông tin xác thực. Web và giao diện dùng chung FastAPI; không cần Node.js.

## Chuẩn bị

```bash
./setup.sh
```

Script kiểm tra các công cụ, yêu cầu sudo nếu cần cài gói hệ thống, tạo hoặc
sửa môi trường Python không dùng `--clear`, cài các phiên bản đã khóa và chạy
`pip check`/`doctor`. Cần Ubuntu với Python 3.12–3.14 và mạng để tải gói mới.
Nếu web hoặc worker của project đang chạy, dừng chúng trước khi chạy setup để
tránh thay thư viện trong khi tiến trình đang sử dụng.
ShellCheck là công cụ phân tích tùy chọn. Script không tự tạo kho, database,
tài khoản, settings hoặc key. Nếu sudo cần mật khẩu, chạy script trong terminal
tương tác. Một môi trường ảo bị hỏng là symlink hoặc file bất thường sẽ không
bị thay thế tự động.

Để tạo **demo mới** riêng ngoài project, dùng
`bash scripts/prepare-web-demo.sh --allow-backup-jobs`. Làm theo các lệnh mà
script in ra để khởi tạo database và tạo quản trị viên bằng nhập kín. Cấu hình
demo mới có thể bật riêng `allow_restore_jobs` và `allow_maintenance_jobs` nếu
cần; không thay đổi cấu hình đang dùng. Với runtime đã có, dùng lại settings và
admin; xem [triển khai systemd](DEPLOYMENT-SYSTEMD-USER.md).

## Khởi động

```bash
./start.sh --settings /duong/dan/tuyet/doi/settings.json
```

Script tạo hai **transient user service** `backupctl-local-web.service` và
`backupctl-local-worker.service`, kiểm tra `/healthz` và trạng thái tiến trình.
Không start nếu tên unit thuộc dịch vụ khác, cổng đã có tiến trình khác, hoặc
hai service đang trỏ đến settings khác. Lần đầu script ghi đường dẫn settings
vào `${XDG_CONFIG_HOME:-$HOME/.config}/backupctl-console/settings-path` nếu file
chưa có. Những lần sau có thể chạy `./start.sh`; `BACKUPWEB_SETTINGS` hoặc
`--settings` chọn settings khác mà không ghi đè file này.

Launcher này chỉ hỗ trợ origin HTTP `127.0.0.1` có cổng rõ ràng; nó không mở
dịch vụ ra mạng. Mở URL `/login` mà script in ra. Hai unit tạm **không được
enable**, không tự chạy sau reboot/đăng xuất và không thay hai unit quản lý
chính thức của project. Muốn khởi động cùng user manager, sử dụng công cụ và
quy trình trong [DEPLOYMENT-SYSTEMD-USER.md](DEPLOYMENT-SYSTEMD-USER.md).

Kiểm tra trạng thái và log:

```bash
systemctl --user status backupctl-local-web.service backupctl-local-worker.service
journalctl --user -u backupctl-local-web.service -u backupctl-local-worker.service -n 50 --no-pager
```

## Dừng

```bash
./stop.sh
```

Script chỉ dừng đúng hai unit tạm của project khi nhận diện khớp. Nếu có job
đang chờ/chạy hoặc lượt AI còn trong hạn, script từ chối dừng và yêu cầu chờ.
Sau khi đóng web, script kiểm tra lại trước khi dừng worker. Một yêu cầu đang
được gửi đồng thời có thể khiến lần dừng chỉ đóng web; chờ job kết thúc rồi
chạy lại script. Không dùng script này để dừng các service systemd chính thức.

## Gemini

Gemini mặc định tắt. Muốn dùng thật cần file API key riêng quyền 600/400 ngoài
project, nguồn và kho; cấu hình model/key trong settings và bật quyền AI theo
[WEB-AI.md](WEB-AI.md). Không đưa key vào dòng lệnh hoặc Git. Gọi Gemini thật
có thể tính phí; phiên bản SDK được kiểm thử bằng mock không chứng minh dịch vụ
thật đã trả lời thành công. Nếu thay settings khi đang chạy, đợi tác vụ xong,
dừng rồi khởi động lại hai service.
