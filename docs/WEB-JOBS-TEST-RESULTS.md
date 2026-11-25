# Kết quả nghiệm thu hàng đợi và worker — đợt 3

Bản ghi lịch sử của đợt tương ứng. Mở rộng hiện tại và bằng chứng đợt 4 ở [WEB-RESTORE.md](WEB-RESTORE.md), [WEB-RESTORE-TEST-RESULTS.md](WEB-RESTORE-TEST-RESULTS.md).

Ngày kiểm chứng: **24/11/2026**, Asia/Ho_Chi_Minh. Phạm vi: backup thật từ web qua SQLite và worker riêng, giữ FastAPI/Jinja2/Bootstrap/JavaScript thuần và Bash/Restic. Hướng dẫn vận hành, nâng cấp và lệnh hai terminal: [WEB-JOBS.md](WEB-JOBS.md).

## Bảo toàn và nền

- Đã đọc yêu cầu, code thực tế, README web và tài liệu/nghiệm thu đợt 1–2; không có AGENTS.md áp dụng trong workspace hoặc các thư mục cha đã kiểm tra.
- `git status --short` vẫn báo `fatal: not a git repository (or any of the parent directories): .git`. Không init/reset/clean/commit/push. Không suy ra trạng thái theo dõi file nhạy cảm từ một kho Git không hợp lệ.
- Bản đối chiếu chỉ mã nguồn/tài liệu tại `/tmp/backupctl-jobs-baseline.UpmDT8`; không sao chép cấu hình, kho, mật khẩu hoặc DB/session đang sử dụng.
- Trước sửa: **60 ca web đạt**, không skip; **46 nhóm Bash đạt** (27 tích hợp + 17 status + 2 demo), bash -n trên 16 file và ShellCheck đạt.
- Không tạo lại hay nâng cấp trực tiếp database, tài khoản, demo hoặc settings đang dùng của người dùng; không tự bật `allow_backup_jobs`. Lệnh migration được chuẩn bị và kiểm thử trên DB tạm trước khi bàn giao để người dùng chạy trên runtime đã chọn.
- Mọi bài test ghi dùng dữ liệu giả, config/repository/runtime riêng dưới `/tmp`, UID thường. Công cụ demo được thử với HOME tạm. Không chạy backup vào kho đang sử dụng, không cài/bật service hoặc timer thật.

## Môi trường

Ubuntu 26.04.1 LTS; UID 1000; Python 3.14.4; Bash 5.3.9; Restic 0.18.1; ShellCheck 0.11.0; Chrome 155.0.8059.39 có sẵn. Giữ dependency khóa trong `web/requirements.lock`, không thêm thư viện hàng đợi hoặc framework frontend. SQLAlchemy 2.0.58, FastAPI 0.165.0, Jinja2 3.1.6, pytest 9.2.0, Playwright 1.65.2.

## Kết quả tổng

- Toàn bộ web: **82 passed, 1 warning**, mã thoát 0, không skip; 198,50 giây. Gồm 60 ca nền và 22 ca bổ sung đợt 3.
- Sau chỉnh vị trí snapshot/mã CLI trong chi tiết và bảo vệ không gửi tín hiệu sau khi reap tiến trình: nhóm Chrome/HTTP cùng stop/crash/timeout chạy lại **5 passed, 17 deselected, 1 warning**, mã thoát 0. Các ca deselected không tính thêm vào tổng 82.
- Bash cuối: **46 nhóm đạt** (27 tích hợp + 17 status + 2 demo), mã thoát 0; `bash -n` trên **16 file** và ShellCheck đạt.
- Ruff check và format check đạt trên **32 file Python**; `pip check` báo `No broken requirements found.`
- **12 tài liệu Markdown** do project phát triển, **62 khối Bash** qua `bash -n`, liên kết nội bộ hợp lệ. Giữ nguyên tài liệu/giấy phép thư viện.
- Công cụ demo sau thêm cờ bật ghi được kiểm tra riêng: **1 passed**, không skip; ba lần chuẩn bị ở HOME tạm giữ demo cũ.

Không tính các lượt thất bại trước sửa fixture hoặc ca bị deselect/skip là ca đạt.

Các lệnh nghiệm thu từ thư mục gốc:

```bash
web/.venv/bin/python -m pytest -c web/pyproject.toml -q
bash scripts/verify.sh
web/.venv/bin/ruff check web/app web/tests
web/.venv/bin/ruff format --check web/app web/tests
web/.venv/bin/python -m pip check
```

Một lượt chạy TestClient trong sandbox bị kẹt và đã được dừng đúng tiến trình kiểm thử; các lượt nghiệm thu sử dụng quyền chạy loopback/Chrome và tiến trình con cần thiết, không chạy bằng root. Có cảnh báo bên thứ ba `StarletteDeprecationWarning` về HTTPX như nền đợt trước; không ẩn hoặc tính là lỗi sản phẩm.

## Bằng chứng theo loại kiểm thử

| Loại | Đã kiểm tra bằng gì |
|---|---|
| SQLite/auth thật | Dựng riêng schema đợt 2, giữ nguyên từng hàng admin/session/login_limit qua migration hai lần; sao lưu Online Backup API, quyền 600, integrity_check và từ chối ghi đè |
| HTTP TestClient + SQLite thật | Chưa login, CSRF thiếu, Origin sai, chỉ xem, field/header lạ, phân trang sai, 404, lỗi DB không trả rỗng; offline/stale trả trạng thái rõ |
| Gửi lặp đồng thời | Sáu POST cùng key chạy đồng thời chỉ tạo một ID; key khác cùng phạm vi nhận 409; gửi lại key cũ khi worker offline vẫn trả job đã commit |
| Worker thật | Hai tiến trình worker không cùng lấy khóa; claim ngắn; config đổi sau enqueue không được chạy; đổi đích symlink nguồn nhưng giữ JSON cũng bị chặn |
| Restic thật | Backup tạo snapshot; audit start/end đúng correlation; code 0/fresh; file mode 000 bằng UID thường ra 3/incomplete; sai mật khẩu 12; ứng dụng flock bận 75 |
| Khóa Restic thật | `restic check --read-data` trên kho tạm có dữ liệu ngẫu nhiên được test giữ bằng SIGSTOP sau khi tạo khóa thật; job nhận 11, không thay khóa; test tiếp tục đúng tiến trình check để nó hoàn tất |
| HTTP loopback + Restic thật | Dừng/khởi động lại server trong lúc worker đang chạy executable chuyển tiếp trì hoãn rồi exec Restic thật; giữ job/phiên, backup hoàn tất và snapshot tồn tại; timeout đọc đặt 0,1 giây không áp vào ghi |
| Chèn lỗi có kiểm soát | Worker thật + Bash/audit thật + executable Restic giả để giữ tiến trình lâu: timeout/SIGTERM/SIGKILL; con thuộc job dừng, tiến trình sleep ngoài job còn sống; chỉ một audit start, không chạy lại, job interrupted và chặn ghi mới |
| Heartbeat cũ với tiến trình còn sống | SIGSTOP đúng worker do test tạo, làm heartbeat cũ; backup giả vẫn sống, job vẫn running, API báo stale và worker mới không lấy được khóa; SIGCONT rồi dừng có kiểm soát |
| Summary/đầu ra giả | JSONL hợp lệ trên 1 MiB và stderr có chuỗi bí mật giả; giới hạn 1024 byte không kill backup, vẫn lấy summary; DB/HTTP không chứa chuỗi bí mật hoặc raw log. Mã 3 không có snapshot vẫn incomplete |
| Phục hồi từ audit | Sau job thật thành công, tạo snapshot khác bằng CLI; dựng tình huống DB chưa ghi terminal state. Worker lấy lại đúng snapshot của correlation cũ, không lấy snapshot CLI mới nhất, không thêm audit start |
| Chrome + HTTP + Restic thật | Login → hộp xác nhận đúng nguồn/kho → POST 202 → job thành công → ID đầy đủ → xuất hiện trên Snapshot và Tổng quan. Kiểm tra lỗi console/page, responsive 1366×768 và 390×844, ảnh dữ liệu thật của kho tạm |
| Hồi quy đợt 1–2 | Giữ toàn bộ test auth, parser/adapter/timeout/output cap của API đọc, HTTP loopback, Restic read-only, bốn trang, login, XSS, expiry, polling, phân trang, CSP và reduced-motion |
| Công cụ demo | Hai lần mặc định chỉ xem và một lần có cờ bật ghi tạo ba thư mục khác nhau; config demo cũ giữ hash, không tạo DB/admin và không ghi đè settings cũ |

Các kết quả từ executable giả **không** chứng minh snapshot đã được Restic tạo. Chỉ các bài “Restic thật” và luồng Chrome/HTTP thật được dùng làm bằng chứng backup/snapshot thật. Audit vẫn là nguồn chứng minh cho status; không chỉnh timestamp/log để làm mới dashboard.

Trong quá trình hoàn thiện, đã sửa fixture đầu ra dài để phát JSON Lines hợp lệ với Bash CLI, sửa cách test đợi sidebar mà vẫn giữ CSP cấm unsafe-eval, và đọc ID qua URL trang Tác vụ sau chuyển trang để tránh mất response body trong Chrome. Các lượt lỗi trước sửa không được tính đạt.

## Ảnh và kiểm tra trực quan

Ảnh dùng Chrome headless với profile mới và tài khoản giả của test; không dùng cookie/profile cá nhân. CSS, font, icon và Bootstrap phục vụ local, giữ nguyên giấy phép bên thứ ba.

- [Hộp xác nhận kho và nguồn](screenshots/backup-confirmation.png).
- [Danh sách Tác vụ](screenshots/jobs.png).
- [Chi tiết backup thành công](screenshots/job-succeeded.png).
- [Tác vụ trên màn hình nhỏ](screenshots/jobs-mobile.png).
- [Snapshot của lần backup web](screenshots/backup-snapshot.png).
- [Tổng quan sau backup](screenshots/backup-dashboard.png).

Đã xem ảnh trực tiếp, giữ bảng màu navy–xanh ngọc, đưa snapshot/mã CLI lên đầu chi tiết, tránh ảnh mobile chụp giữa chuyển cảnh. Không chỉ dựa vào HTTP/template để tuyên bố kiểm tra trực quan. Bộ ảnh bốn trang và login của đợt 2 cũng được bộ hồi quy Chrome tạo lại trong `docs/screenshots/`.

## File thêm và sửa

| Nhóm | File |
|---|---|
| Hàng đợi/migration | Thêm `web/app/migrations.py`, `job_schemas.py`, `services/jobs.py`, `routes/jobs.py`, `backup_database.py`; sửa `models.py`, `database.py`, `settings.py`, `main.py`, `manage.py` |
| Worker | Thêm `web/app/worker.py`, `process_guard.py`; sửa tối thiểu `lib/cli.sh`, `lib/common.sh` để kiểm tra context và ghi correlation |
| Giao diện | Thêm `web/app/static/jobs.js`; sửa `dashboard.js`, `api.js`, `ui.js`, `console.css`, `templates/dashboard.html`, `routes/pages.py` |
| Demo/test | Sửa `scripts/prepare-web-demo.sh`, `web/tests/test_persistent_demo.py`; thêm `test_jobs.py`, `test_jobs_browser.py`; cập nhật phiên bản/mô tả `web/pyproject.toml`, không đổi dependency |
| Tài liệu | Thêm tài liệu này và `WEB-JOBS.md`; cập nhật `README.md`, `web/README.md`, `DASHBOARD.md`, liên kết các báo cáo lịch sử, `REFERENCES.md`; thêm sáu ảnh đợt 3 và làm mới ảnh hồi quy |

## Giới hạn chưa kiểm chứng

Không có mô phỏng mất điện ở mức phần cứng, kernel panic, ổ đầy/hỏng thật, filesystem mạng, nhiều máy, người cùng UID cố tình phá khóa/DB, phiên bản Python/Restic khác hoặc hệ điều hành ngoài Linux. Nhóm ngắt tiến trình dùng Restic giả để chèn thời gian chạy xác định; không tuyên bố đã tạo mọi loại lỗi phần cứng bằng Restic thật. Không cài service worker hay chạy timer thật.

Chưa có restore/config/timer control/retention apply/AI từ web; không có nút cancel, tự unlock, tự retry job đã bắt đầu hoặc tiến độ giả. Jobs không phải toàn bộ lịch sử CLI/timer. Cấu hình JSON là nguồn duy nhất; database hiện có của người dùng vẫn cần được sao lưu và migration bằng lệnh trong [WEB-JOBS.md](WEB-JOBS.md).
