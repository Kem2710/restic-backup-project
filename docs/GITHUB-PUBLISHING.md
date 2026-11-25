# Công bố mã nguồn trên GitHub

Repository dự kiến: `tranvanvu06/restic-backup-project`, chế độ **Private**, nhánh `main`. Không chạy trình triển khai hoặc tạo lại demo/admin/database để đưa mã nguồn lên GitHub.

## Phạm vi được đưa vào Git

- Mã Bash/Python/JavaScript, test, template HTML và systemd.
- Tài liệu Markdown, ảnh minh họa từ bộ kiểm thử và tài nguyên giao diện phục vụ local.
- `config/example.json`, `web/settings.example.json`, cấu hình mẫu và danh sách loại trừ không có secret.
- Giấy phép và thông báo bản quyền của Bootstrap, Popper và Noto Sans được giữ nguyên.

Không đưa key/password/token, `.env`, settings đang dùng, SQLite/phiên đăng nhập, runtime, kho Restic, dữ liệu nguồn/restore, log cá nhân, `.venv`, cache hoặc file tạm vào Git. `.gitignore` cũng chặn thư mục cấu hình công cụ `.aws`, `.codex`, `.agents`. Các file đó vẫn giữ nguyên trên máy.

Các output kiểm thử/chẩn đoán tại `docs/test-output/` chỉ được giữ cục bộ, ngoài [README giải thích](test-output/README.md). Báo cáo Markdown giữ số liệu và đường dẫn bằng chứng để đối chiếu trong workspace; các liên kết tới artifact cục bộ không có file tương ứng trên GitHub. Không nhận README giải thích là bằng chứng thay thế.

## Kiểm tra trước mỗi lần push

1. Xác minh đúng owner/repository, nhánh và visibility Private trước khi push. Không dùng URL có token hoặc mật khẩu.
2. Xem danh sách file dự định commit; kiểm tra `.gitignore` chưa đủ nếu file đã tracked. Không công bố dữ liệu đang dùng chỉ vì repository là Private.
3. Quét nội dung dự định commit và **toàn bộ lịch sử sẽ push** bằng công cụ phát hiện secret; không in giá trị phát hiện được. Nếu có phát hiện, xử lý trước khi push, không chỉ thêm ignore.
4. Tạo commit mô tả đúng thay đổi; push thông thường, không force-push hoặc ghi đè lịch sử remote.
5. Đối chiếu commit trên remote và xác nhận repository vẫn Private sau khi push. Không restart web/worker hoặc thay timer/settings/DB để thực hiện việc này.

Mốc đưa project hiện có vào Git bắt đầu từ thư mục `.git` rỗng, chưa có branch/remote/lịch sử hợp lệ trước khởi tạo. Không có lịch sử cũ trong workspace để giữ lại hoặc viết lại. Nếu repository đích đã có lịch sử ở lần thực hiện sau, cần fetch/đối chiếu và bảo toàn lịch sử đó.

**Nghiệm thu Gemini thật thành công vẫn đang chờ — successful live AI acceptance pending.** Các ảnh và test AI dùng dịch vụ giả phục vụ kiểm thử không chứng minh Gemini thật đã phân tích thành công. Kết quả nghiệm thu vận hành và các giới hạn xem [báo cáo Đợt 7](STAGE7-TEST-RESULTS.md).
