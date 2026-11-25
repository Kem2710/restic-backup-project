# Nguồn tham khảo chính thức và quyết định triển khai

Mã đã được đối chiếu tài liệu **Restic 0.18.1**, đúng phiên bản dùng trong kiểm thử tích hợp (kiểm tra các thành phần phối hợp bằng thao tác thật). Không clone mã nguồn Restic. Liên kết cố định phiên bản tránh mô tả thay đổi theo bản mới nhất.

| Tài liệu chính thức | Nội dung sử dụng |
|---|---|
| [Cài đặt](https://restic.readthedocs.io/en/v0.18.1/020_installation.html) | Cài Restic CLI, tức giao diện dòng lệnh, từ gói hệ thống |
| [Chuẩn bị kho](https://restic.readthedocs.io/en/v0.18.1/030_preparing_a_new_repo.html) | Password file (file mật khẩu) và khởi tạo chủ động |
| [Sao lưu](https://restic.readthedocs.io/en/v0.18.1/040_backup.html) | Loại trừ, nhiều nguồn và mã thoát đầy đủ/không đầy đủ |
| [Lập trình kịch bản](https://restic.readthedocs.io/en/v0.18.1/075_scripting.html) | Mã lỗi, JSON có cấu trúc và JSON Lines mỗi dòng một đối tượng |
| [Làm việc với kho](https://restic.readthedocs.io/en/v0.18.1/045_working_with_repos.html) | Snapshot (bản ghi dữ liệu tại một thời điểm), danh sách file, toàn vẹn và thống kê |
| [Khôi phục](https://restic.readthedocs.io/en/v0.18.1/050_restore.html) | Chọn snapshot, mẫu include và cấu trúc đường dẫn |
| [Xóa snapshot](https://restic.readthedocs.io/en/v0.18.1/060_forget.html) | Retention (chính sách giữ bản sao), nhóm, xem trước, forget/prune |
| [Sổ tay lệnh](https://restic.readthedocs.io/en/v0.18.1/manual_rest.html) | Các cờ restore/check/stats |
| [systemd.timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) | OnCalendar, Persistent, độ trễ ngẫu nhiên, vòng đời trình quản lý người dùng |
| [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html) | Đặt nháy đối số ExecStart, tác vụ oneshot (chạy một lần rồi kết thúc) |
| [loginctl](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html) | Lingering: giữ trình quản lý tài khoản hoạt động sau đăng xuất và từ lúc khởi động |
| [systemctl](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html) | Mã status khi inactive và thuộc tính có cấu trúc từ show |
| [Giao diện D-Bus systemd](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.systemd1.html) | LoadState, ActiveState, Result và mốc thời gian của unit (đơn vị quản lý systemd) |

Tài liệu systemd liên kết bản chính thức hiện hành; cú pháp thực tế được kiểm tra bằng công cụ cài trên môi trường ghi trong TEST-RESULTS.md. Thuộc tính không sẵn có được biểu diễn null/unknown, không tự suy ra dữ kiện.

Các module Bash của project, kiểm tra cấu hình, CLI/menu, guard (điều kiện chặn thao tác không an toàn), điều phối status, kiểm thử và tài liệu là phần phát triển cho đồ án. Thuật toán Restic và mã dependency (thành phần phụ thuộc) không phải phần nhóm tự viết. Không dịch/sửa giấy phép, thông báo bản quyền hoặc tài liệu bên thứ ba; bảng này chỉ diễn giải cách project sử dụng nguồn tham khảo.


## Hàng đợi và bảo vệ tiến trình đợt 3

| Tài liệu chính thức | Cách dùng trong project |
|---|---|
| [SQLite Online Backup API của Python](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup) | Bản sao database nhất quán, không copy trực tiếp file đang mở |
| [Giao dịch SQLite trong SQLAlchemy 2.0](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#enabling-non-legacy-sqlite-transactional-modes-with-the-sqlite3-or-aiosqlite-driver) | `autocommit=False`, DDL có transaction và chỉ mục duy nhất |
| [pidfd trong Python](https://docs.python.org/3/library/os.html#os.pidfd_open) | Tham chiếu vòng đời tiến trình của worker, tránh nhận dạng bằng PID tái sử dụng |
| [PR_SET_PDEATHSIG của Linux](https://man7.org/linux/man-pages/man2/PR_SET_PDEATHSIG.2const.html) | Bảo vệ chết theo cha, kết hợp pidfd kiểm tra cuộc đua khi khởi chạy |

Thiết kế và giới hạn thực tế ở [WEB-JOBS.md](WEB-JOBS.md); bằng chứng phân biệt mô phỏng/Restic thật/trình duyệt thật ở [WEB-JOBS-TEST-RESULTS.md](WEB-JOBS-TEST-RESULTS.md). Không nhận cơ chế kernel thay cho kiểm tra quyền sở hữu hoặc bằng chứng audit.


## Duyệt file và khôi phục từ web đợt 4

- [JSON ls/restore của Restic 0.18.1](https://restic.readthedocs.io/en/v0.18.1/075_scripting.html): loại bản ghi, metadata snapshot, node và summary; project không đọc filesystem nguồn để dựng cây.
- [Mã xuất JSON restore đúng phiên bản 0.18.1](https://github.com/restic/restic/blob/v0.18.1/internal/ui/restore/json.go): bộ đếm bằng 0 dùng `omitempty`; không giả thiếu trường bằng 0 là thiếu summary. Kết quả còn đối chiếu mã CLI, audit, target và `--verify`.
- [Khôi phục Restic 0.18.1](https://restic.readthedocs.io/en/v0.18.1/050_restore.html): cấu trúc đường dẫn dưới target và lựa chọn đường dẫn; CLI của project escape ký tự glob và xác nhận node chính xác.

Xem [triển khai/giới hạn](WEB-RESTORE.md) và [kết quả kiểm thử thực tế](WEB-RESTORE-TEST-RESULTS.md). Không sửa giấy phép hoặc nhận nghiệp vụ Restic là phần Python tự viết.


## Chính sách, lịch và bảo trì từ web đợt 5

- [JSON check/forget của Restic 0.18.1](https://restic.readthedocs.io/en/v0.18.1/075_scripting.html): nhóm host/paths, kết quả giữ/xóa và kiểm tra kho. Python chỉ chọn trường/lưu kết quả, không tự tính lại retention.
- [busctl của systemd](https://www.freedesktop.org/software/systemd/man/latest/busctl.html): truy vấn D-Bus có kiểu và JSON, đối chiếu argv của ExecStart có hiệu lực.
- [systemd.timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html): Persistent, RandomizedDelaySec, AccuracySec và phạm vi lần chạy dự kiến.

Thiết kế/giới hạn ở [WEB-MANAGEMENT.md](WEB-MANAGEMENT.md); [bằng chứng kiểm thử](WEB-MANAGEMENT-TEST-RESULTS.md) phân biệt công cụ thật, dữ liệu Restic thật, Chrome/HTTP và systemd mô phỏng. Không thay đổi tài liệu/giấy phép của bên thứ ba.


## AI hỗ trợ phân tích sự cố đợt 6

- [Google Gen AI SDK chính thức](https://googleapis.github.io/python-genai/) và [google-genai 3.6.1](https://pypi.org/project/google-genai/3.6.1/): async client, generate_content, HttpOptions/retry và schema. Project khóa dependency, không dùng thư viện Google SDK cũ.
- [Structured output](https://ai.google.dev/gemini-api/docs/structured-output): ràng buộc JSON và kiểm tra kiểu; không chứng minh nội dung model đúng. Backend còn kiểm tra mã bằng chứng và giới hạn.
- [Danh mục model](https://ai.google.dev/gemini-api/docs/models), [API key](https://ai.google.dev/gemini-api/docs/api-key): quản trị viên tự chọn model khả dụng và tạo key kín, không gửi key vào chat.
- [JSON lỗi backup Restic 0.18.1](https://github.com/restic/restic/blob/v0.18.1/internal/ui/backup/json.go): error được ghi trên stderr với message và item; chỉ giữ tín hiệu đóng sau đối chiếu chính xác, không lưu raw message/path.

Xem [thiết kế, dữ liệu gửi và giới hạn](WEB-AI.md), [nghiệm thu thực tế](WEB-AI-TEST-RESULTS.md). Provider giả dùng riêng cho kiểm thử, không nhận là Gemini thật. Giữ nguyên giấy phép và thông báo bản quyền thư viện.
