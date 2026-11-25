# Kết quả nghiệm thu duyệt snapshot và restore — đợt 4

Ngày **24/11/2026**, Asia/Ho_Chi_Minh. Hướng dẫn nâng cấp và dùng lại demo/admin: [WEB-RESTORE.md](WEB-RESTORE.md). Phân biệt kiểm thử HTTP TestClient (gọi ứng dụng trong tiến trình), HTTP loopback (server thật), executable giả có kiểm soát, Restic thật và Chrome thật.

## Bảo toàn trước sửa

- Đọc yêu cầu, code Bash restore/khóa/audit, adapter/schema/security, jobs/worker/migration và tài liệu đợt 1–3. Không có AGENTS.md áp dụng trong workspace/các thư mục cha đã kiểm tra.
- `git status --short` vẫn báo `fatal: not a git repository (or any of the parent directories): .git`. Không init/reset/clean/commit/push, không ghi đè thay đổi có sẵn.
- Bản đối chiếu **chỉ mã nguồn/tài liệu** tại `/tmp/backupctl-restore-baseline.jhVHqX`; không sao chép settings, kho, password, SQLite/session đang dùng.
- Nền trước sửa: **82 ca web đạt**, không skip, 201,77 giây; **46 nhóm Bash đạt** (27 tích hợp + 17 status + 2 demo), bash -n trên 16 file và ShellCheck đạt. Không ghi nhận lỗi chức năng nền có sẵn trong hai bộ này.
- Không tạo lại demo/database/admin; không migration runtime đang dùng; không đổi settings hoặc tự bật restore. Mọi bài ghi dùng nguồn/kho/config/state/runtime/target riêng dưới `/tmp`, UID thường, dữ liệu giả. Không phục hồi dữ liệu cá nhân hoặc tự bật service/timer.

## Kết quả nghiệm thu

- Lượt toàn bộ: **107 passed, 1 warning**, mã thoát 0, **không skip**, 436,74 giây. Gồm 82 ca nền và 25 ca mới tại thời điểm chạy.
- Sau đó bổ sung kiểm tra thành phần cha world-writable dù root con quyền 700: **4 passed, 21 deselected, 1 warning**, mã thoát 0; một ca mới, ba ca chạy lại. Các ca deselected không được tính là ca đạt mới.
- Kiểm tra riêng restore chịu đúng flock kho dùng chung với backup: **1 passed, 25 deselected, 1 warning**, mã thoát 0, 8,00 giây. Khóa thật do test giữ mô phỏng backup đang giữ flock; worker/CLI restore thật trả 75 và không tạo target.
- Hiện thu thập **109 ca**: đã chạy đạt đủ các ca duy nhất qua lượt tổng 107 và hai ca bổ sung mới. Không gọi đây là một lượt `109 passed`; ba ca chạy lại trong nhóm guard không cộng thêm.
- Bash cuối: **46 nhóm đạt**, mã thoát 0; `bash -n` trên **16 file**, ShellCheck đạt. Ls được làm chỉ đọc audit nhưng vẫn giữ kiểm tra cấu hình/khóa và dọn thư mục tác vụ.
- Ruff check và format check đạt trên **38 file Python**; `pip check` báo `No broken requirements found.` Không thêm dependency vào lock, không cài Python hệ thống.
- Tài liệu: **14 file Markdown** do project phát triển, **69 khối Bash** qua `bash -n`, liên kết nội bộ hợp lệ. Giữ nguyên giấy phép/tài liệu thư viện.
- Cảnh báo duy nhất của pytest là `StarletteDeprecationWarning` về HTTPX của bên thứ ba, giữ nguyên từ nền; không tắt cảnh báo để làm báo cáo sạch.

Môi trường: Ubuntu 26.04.1 LTS, UID 1000; Python 3.14.4, Restic 0.18.1, Bash 5.3.9, ShellCheck 0.11.0, SQLAlchemy 2.0.58, FastAPI 0.165.0, Jinja2 3.1.6, Playwright 1.65.2, Chrome 155.0.8059.39 có sẵn. Không dùng profile Chrome hoặc mật khẩu cá nhân.

## Bằng chứng chức năng

| Nội dung | Bằng chứng thực tế |
|---|---|
| Migration đợt 3 → 4 | Dựng schema 3 với admin, session, rate-limit, worker và backup job có snapshot. Migration hai lần giữ nguyên từng hàng và SQL DDL của bảng backup; chỉ thêm bảng restore/index và phiên bản |
| Xác thực và quyền riêng | API duyệt chưa login 401; restore thiếu login 401, CSRF/Origin sai 403; mặc định restore tắt dù backup bật; body có target tùy ý/latest/ID sai/traversal bị 422 |
| Duyệt từ snapshot thật | Ls qua Bash/Restic, ID đầy đủ/prefix/latest, phân trang, tên tiếng Việt/nháy/glob chính xác; thư mục thiếu không trả rỗng; audit giữ nguyên và thư mục tác vụ được dọn |
| Giới hạn và prefix không duy nhất | CLI giả riêng tạo lỗi phân giải, đầu ra quá giới hạn và 101 node khi giới hạn 100; trả 404/502, không có `items` rỗng giả. Đây không phải tạo collision (trùng prefix) bằng hàng chục nghìn backup thật |
| Hai phiên bản Restic thật | Lưu dữ liệu/hash v1 ngoài nguồn, backup v1, sửa report/xóa deleted.txt, lưu v2 và backup v2. Xóa nguồn, restore từng snapshot vào hai target UUID khác nhau, SHA-256 khớp đúng từng phiên bản |
| File xóa nhầm | Có trong target của snapshot cũ, không có trong snapshot mới; không so bản cũ với nguồn hiện tại đã thay đổi |
| Chọn file/thư mục thật | Đường dẫn có dấu cách, tiếng Việt, nháy và `[]*?`; nội dung đúng, không khôi phục file khác ngoài mục chọn. File rỗng cũng được khôi phục thật |
| Cố định latest | Duyệt latest ra ID đầy đủ, enqueue ID đó, tạo backup mới trước worker. Kết quả vẫn đúng snapshot đã xác nhận |
| Xóa snapshot sau enqueue | Restic `forget` chỉ trên kho test; worker báo failed/mã 66 `snapshot_or_selection_missing`, không tạo target và không chọn snapshot mới |
| Đích an toàn | Chặn root qua symlink, target symlink/đã có dữ liệu, root chồng runtime/nguồn gốc snapshot cũ; config đổi sau enqueue bị từ chối; giữ marker và không ghi đè |
| Quyền restore độc lập | Worker chỉ có restore được bật vẫn xử lý thành công; backup bị tắt không tước hoặc cấp nhầm quyền restore |
| Idempotency và hàng đợi chung | Gửi lại cùng key trả cùng ID; body khác 409. Ba POST đồng thời cùng key chỉ có một job. Backup chặn restore và restore chặn backup cùng phạm vi; API danh sách chung giữ loại tác vụ rõ |
| Timeout/dừng/crash restore | Worker/Bash thật với executable chuyển tiếp sang Restic thật cho các lệnh đọc, nhưng giữ nhánh restore bằng chờ có kiểm soát và tạo file partial giả. Mã timeout/SIGTERM/SIGKILL dẫn interrupted, không success từ target tồn tại; partial giữ nguyên, không chạy lại, tiến trình sleep ngoài job không bị kill |
| Đối chiếu sau crash | Job interrupted chặn yêu cầu ghi mới; chỉ một audit start cho cùng correlation. Review cần khóa riêng và không xóa target. Job đã có audit restore verified nhưng DB chưa ghi kết quả được khôi phục đúng kết quả, không thực thi lại |
| Audit và độ mới backup | Restore ghi action/correlation/snapshot/target/mục chọn, verified theo `--verify`; mốc `last_full_backup` giữ nguyên sau hai lần restore thật. Không viết timestamp/log để làm backup fresh |
| Hồi quy | Giữ 82 ca auth/adapter/parser/API đọc, migration cũ, jobs backup, khóa, lỗi/gián đoạn, HTTP restart, dashboard/login/responsive/XSS/expiry/polling/CSP đợt 1–3 |

Các phép thử ngắt không được nhận là Restic đã thực hiện mọi dạng khôi phục một phần thật: file partial do chương trình test tạo để kiểm tra việc giữ dữ liệu và không suy ra success. Bằng chứng nội dung khôi phục thật là các ca v1/v2, file/thư mục, file rỗng và Chrome bên dưới. Không tính các lượt lỗi trong quá trình hoàn thiện fixture/parser/CSP là đạt.

Bộ đếm summary được đối chiếu với đầu ra Restic **0.18.1 thực tế**: trường bằng 0 có thể bị lược khỏi JSON; khi chọn một file, `files_restored` có thể lớn hơn `total_files` do các thư mục cha. Không dùng chúng để tạo phần trăm. Hoàn tất vẫn cần CLI 0, đủ byte, không skip, audit đúng job/đích và verified. Thiếu summary hoặc bằng chứng không đủ sẽ không thành succeeded.

## Chrome, HTTP và ảnh

Chrome headless chạy cùng Uvicorn loopback, SQLite, worker và Restic thật trên dữ liệu tạm:

1. Login bằng admin giả của fixture; mở hộp backup với **hai nguồn** và kiểm tra hai khối không chồng/nối liền bằng vị trí thực trong browser.
2. Vào Snapshot, chọn Xem file của snapshot cũ, đi qua từng thư mục tới nguồn; chọn deleted.txt vốn đã xóa khỏi nguồn hiện tại.
3. Xác nhận snapshot/đường dẫn/target gốc và thông báo không ghi đè nguồn; POST 202, chuyển Tác vụ, chờ đúng job restore succeeded.
4. Đọc job qua API có cùng cookie, kiểm tra file vật lý dưới đúng target, so SHA-256 với dữ liệu v1; xác nhận nguồn không bị tạo/ghi lại.
5. Sao chép đường dẫn kết quả và kiểm tra toast tiếng Việt. Kiểm tra console/page không lỗi; không dùng CSS/SVG data: cần nới CSP.
6. Kiểm tra 1366×768 và 390×844 không tràn ngang, chụp sau chuyển cảnh sidebar; xem ảnh trực tiếp để kiểm tra chữ, đường dẫn và bố cục.

Ảnh dùng dữ liệu Restic thật trong fixture, không fake API cho bộ ảnh này:

- [Duyệt nội dung snapshot](screenshots/snapshot-files.png).
- [Duyệt trên màn hình nhỏ](screenshots/snapshot-files-mobile.png).
- [Xác nhận khôi phục](screenshots/restore-confirmation.png).
- [Khôi phục thành công](screenshots/restore-succeeded.png).
- [Job restore trong danh sách chung](screenshots/restore-jobs.png).
- [Hai nguồn backup được tách khối](screenshots/backup-sources-separated.png).

CSP vẫn `script-src 'self'`, `img-src 'self'`, không thêm unsafe-eval/data: để che lỗi. Radio chọn mục dùng hiển thị gốc của trình duyệt thay ảnh data: mặc định của Bootstrap. Giữ font/icon/CSS/JS local và giấy phép thư viện. Không tuyên bố kiểm tra trực quan chỉ dựa trên HTML/TestClient.

## File thêm/sửa và quyết định thiết kế

| Nhóm | File |
|---|---|
| Bảng/migration | Sửa `web/app/models.py`, `migrations.py`, `manage.py`, `job_schemas.py`, `settings.py`; thêm `file_schemas.py`. Bảng `backup_jobs` giữ nguyên CHECK backup; bảng mới `restore_jobs`, schema 4 |
| API/adapter | Thêm `web/app/routes/restore.py`, `services/snapshot_files.py`, `services/restore_policy.py`; sửa `services/jobs.py`, `routes/jobs.py`, `services/cli_adapter.py`, `main.py` |
| Worker và Bash | Sửa `web/app/worker.py`, `lib/cli.sh`, `lib/operations.sh`. Dùng chung claim/khóa/pidfd, timeout restore riêng; CLI giữ --verify/guard và ghi audit restore có cấu trúc; ls không ghi audit |
| Giao diện | Thêm `web/app/static/snapshot-files.js`; sửa `routes/pages.py`, `templates/dashboard.html`, `static/dashboard.js`, `jobs.js`, `api.js`, `ui.js`, `console.css`. Không framework/build mới |
| Kiểm thử | Thêm `web/tests/test_restore.py`, `test_restore_browser.py`; không xóa test cũ. Tăng metadata package `web/pyproject.toml` lên 0.4.0, không đổi dependency |
| Tài liệu/ảnh | Thêm `WEB-RESTORE.md` và báo cáo này, sáu ảnh mới; cập nhật README gốc/web, DASHBOARD, WEB-JOBS, liên kết các báo cáo lịch sử và REFERENCES; làm mới ảnh hồi quy |

## Lệnh tái kiểm chứng

Từ thư mục gốc, bằng tài khoản thường:

```bash
web/.venv/bin/python -m pytest -c web/pyproject.toml -q
bash scripts/verify.sh
web/.venv/bin/ruff check web/app web/tests
web/.venv/bin/ruff format --check web/app web/tests
web/.venv/bin/python -m pip check
```

Lệnh dùng lại demo thật, sao lưu DB/migration, bật `allow_restore_jobs`, hai terminal và đối chiếu hash ở [WEB-RESTORE.md](WEB-RESTORE.md). Không tạo lại demo/admin hoặc tự đổi settings trong quá trình phát triển.

## Phần chưa kiểm chứng và giới hạn

Chưa mô phỏng mất điện/kernel panic/ổ đầy-hỏng thật, nhiều máy, filesystem mạng, các phiên bản Python/Restic khác hoặc người cùng UID cố tình phá khóa/DB giữa các lệnh. Không sinh collision prefix thật; dùng executable giả rõ nguồn cho lỗi đó. Ngắt restore dài được chèn lỗi có kiểm soát như bảng trên, không nhận là mọi dạng ngắt I/O thực tế của Restic đã được tái hiện.

Cây được đọc đầy đủ trong giới hạn rồi phân trang tại adapter; chưa có duyệt cây cực lớn phía kho, download/ZIP, mở file manager, target tùy ý hoặc chọn riêng symlink. Audit có xoay vòng hữu hạn; thiếu bằng chứng cần đối chiếu thủ công. Giữ kết quả một phần, không tự xóa target/retry/unlock. Restore không thay thế check/diễn tập sao lưu độc lập.

Chưa làm AI, SFTP, config/timer control, retention apply qua web hoặc service worker. Không chạy bằng root, không bật timer/service thật. Database/settings/admin và lịch sử jobs của người dùng đang dùng vẫn cần chính người dùng sao lưu/migration chủ động theo hướng dẫn, chưa bị công cụ phát triển thay đổi.
