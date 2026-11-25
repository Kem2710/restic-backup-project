# Nghiệm thu backend chỉ đọc — đợt 1

Bản ghi lịch sử của đợt tương ứng. Mở rộng hiện tại và bằng chứng đợt 4 ở [WEB-RESTORE.md](WEB-RESTORE.md), [WEB-RESTORE-TEST-RESULTS.md](WEB-RESTORE-TEST-RESULTS.md).

Bản ghi lịch sử đợt 1. Đợt 3 có [nghiệm thu hàng đợi và worker](WEB-JOBS-TEST-RESULTS.md). Dashboard đợt 2 và các kết quả bổ sung được ghi riêng ở [DASHBOARD-TEST-RESULTS.md](DASHBOARD-TEST-RESULTS.md), hướng dẫn tại [DASHBOARD.md](DASHBOARD.md). Không diễn giải giới hạn đợt 1 bên dưới là giao diện hiện tại chưa được triển khai.

Ngày kiểm chứng: **24/11/2026**, Asia/Ho_Chi_Minh. Đây là đợt thêm backend FastAPI và đăng nhập cho project Bash có sẵn, không phải triển khai dashboard/AI. Test fake CLI là kiểm thử với chương trình dòng lệnh giả lập đầu ra/lỗi; test tích hợp Restic dùng công cụ thật và kho tạm; test HTTP loopback là server thật chỉ trên địa chỉ máy cục bộ. Ba nguồn bằng chứng được tách rõ.

## Hiện trạng và bảo toàn trước sửa

- Workspace ban đầu chỉ có Bash CLI/menu, cấu hình JSON, systemd, tests và tài liệu, **chưa có** backend Python, SQLite hoặc dashboard.
- Đã chạy `git status --short`: báo `fatal: not a git repository (or any of the parent directories): .git`. Metadata Git không hợp lệ trong môi trường cung cấp; không reset/clean/init/commit/push. Do đó chưa thể xác định file nhạy cảm nào đã được Git theo dõi. Không khẳng định ignore có thể gỡ file đã tracked.
- Đã lưu bản sao **chỉ mã nguồn/tài liệu cần đối chiếu** tại `/tmp/backupctl-web-baseline.ewk5bZ`, không sao chép kho, password file runtime, cấu hình sử dụng thật hoặc dữ liệu cá nhân. Các password cố định trong mã test cũ là dữ liệu giả để kiểm thử, không phải secret của người dùng.
- Đọc code CLI trước khi viết adapter: status/snapshots/schedule xuất một JSON; logs xuất JSON Lines (mỗi dòng một đối tượng). `status` mã 70 có thể chứa dữ liệu một phần; snapshot/log lỗi không được nhận là danh sách trống.
- Phát hiện `snapshots` cũ append audit dù chỉ xem. Đã sửa tối thiểu để lệnh đọc này không ghi audit, vẫn giữ validation/flock và Restic CLI. Không viết lại logic sao lưu/khôi phục bằng Python.
- `.gitignore` được bổ sung cho `.venv`, Python cache, SQLite và journal, `.env.*`, session, runtime, log/secret/private key. Không có secret runtime nào được thêm vào cây mã nguồn; vẫn cần người dùng kiểm tra tracked files trên Git thật.

## Môi trường thực tế

Ubuntu 26.04.1 LTS, UID 1000, Bash 5.3.9, Restic 0.18.1, ShellCheck 0.11.0; Python **3.14.4**. Backend dependency chỉ cài trong `web/.venv`:

| Thành phần | Phiên bản kiểm chứng |
|---|---|
| FastAPI / Starlette | 0.165.0 / 1.10.0 |
| Pydantic / pydantic-settings | 2.14.4 / 2.16.3 |
| SQLAlchemy | 2.0.58 |
| argon2-cffi | 25.1.0 |
| Uvicorn | 0.54.0 |
| pytest / HTTPX | 9.2.0 / 0.28.1 |
| Ruff | 0.17.6 |

Tất cả dependency gián tiếp nằm trong `web/requirements.lock`; `pip check` báo `No broken requirements found.` Không cài Python package hệ thống, không sudo/apt và không cài/bật service.

Ruff báo `All checks passed!`, định dạng Python đạt trên 20 file. Kiểm tra tài liệu hiện tại: 8 file Markdown do project phát triển, liên kết nội bộ hợp lệ và 47 khối Bash qua `bash -n`; không đổi tài liệu/giấy phép bên thứ ba trong venv.

## Kiểm thử Bash nền trước và sau

| Lần | Kết quả thực tế |
|---|---|
| Trước sửa, trong sandbox | `bash -n`/ShellCheck đạt; restore gặp `lchown ... invalid argument` với metadata `/tmp` do giới hạn môi trường |
| Trước sửa, ngoài sandbox, tài khoản thường | **46 nhóm đạt**: 27 integration + 17 status + 2 demo; exit 0 |
| Sau sửa, ngoài sandbox, tài khoản thường | **46 nhóm đạt**: 27 integration + 17 status + 2 demo; exit 0 |

Không phân loại lỗi ownership trong sandbox là lỗi mới của backend. Không bỏ guard hoặc đổi dữ liệu thật để có kết quả đạt. Bản sửa CLI chỉ làm snapshot query không ghi audit; `scripts/verify.sh` loại `.venv` khỏi tìm file Bash để không kiểm tra mã dependency bên thứ ba như mã nhóm.

Cách chạy:

```bash
bash scripts/verify.sh
```

## Kết quả backend

Tổng cộng **34 ca đạt**, không skip. Chia nhóm nghiệm thu:

| Nhóm | Số ca | Phạm vi thật/giả |
|---|---:|---|
| Unit/auth/fake CLI | 32 | SQLite và Argon2 thật; CLI giả có kiểm soát để thử lỗi, parser, hủy tiến trình, schema và HTTP response |
| Tích hợp Bash/Restic | 1 | Restic thật, config/kho/state/SQLite tạm, FastAPI qua TestClient |
| HTTP loopback + restart | 1 | Uvicorn và TCP/HTTP thật, SQLite thật; CLI giả chỉ trả snapshot rỗng để cô lập vận chuyển |

Các ca parametrized (một tình huống chạy nhiều bộ tham số) được pytest đếm riêng. Không nhận ca HTTP dùng CLI giả là một lần backup thật hoặc timer thật.

```bash
web/.venv/bin/python -m pytest -c web/pyproject.toml -m 'not integration and not live_http' -q
web/.venv/bin/python -m pytest -c web/pyproject.toml -m integration -q
web/.venv/bin/python -m pytest -c web/pyproject.toml -m live_http -q
web/.venv/bin/python -m ruff check web
web/.venv/bin/python -m ruff format --check web
web/.venv/bin/python -m pip check
```

| Hành vi kiểm chứng | Kết quả |
|---|---|
| Tạo admin, xác nhận khác, password ngắn, tạo người thứ hai | PASS; từ chối đúng; CLI hỏi bằng getpass, không có tham số nhận mật khẩu |
| Hash mật khẩu, file runtime | PASS; Argon2id, không plaintext trong SQLite; thư mục 700, DB 600; quyền rộng bị từ chối |
| Truy cập chưa login và trang tài liệu | PASS; bốn API quản trị/session trả 401; `/docs`, `/redoc`, `/openapi.json` không công khai |
| Health và Host/CORS | PASS; health chỉ `{"status":"ok"}`; Host sai bị chặn, không có wildcard CORS |
| Đăng nhập đúng/sai/username không tồn tại | PASS; phản hồi lỗi chung, không lộ password |
| Token phiên | PASS; cookie token ngẫu nhiên, SQLite chỉ có hash; login đổi token, thu hồi phiên trước |
| Cookie HTTP/HTTPS | PASS; HttpOnly, SameSite=Strict; HTTP local không Secure; cấu hình HTTPS kiểm tra cookie Secure bằng TestClient |
| Hết hạn, logout, revoke-sessions | PASS; session thật không dùng lại được, API trả 401 |
| CSRF/Origin | PASS; thiếu/sai token, Origin khác/null/cross-site bị từ chối ở login/logout |
| Rate-limit | PASS; 8 lần/300 giây toàn cục, không reset khi đổi cookie/AuthService; nằm SQLite |
| Input/error | PASS; body quá lớn 413, schema sai 422, không echo password/stack trace |
| JSON và JSON Lines | PASS; phân tích riêng, log rỗng chỉ là rỗng khi CLI thành công; dòng sai không bị bỏ qua |
| Status mã 70 | PASS; JSON hợp lệ trả 207 với `outcome=partial`, giữ trạng thái unknown và mã CLI |
| Inactive và trạng thái nghiệp vụ | PASS; timer disabled/service inactive-success không thành lỗi bus; unknown/overdue/fresh không bị lớp HTTP tự sửa |
| Executable thiếu, CLI lỗi, JSON sai, vượt đầu ra | PASS; data=null, mã lỗi riêng, không giả danh danh sách rỗng |
| Timeout/cancellation | PASS; tiến trình con cùng nhóm bị dừng, tiến trình sleep không liên quan vẫn sống; không chặn event loop |
| Giới hạn đầu ra | PASS cho stdout/stderr; giới hạn tổng, không parse dữ liệu bị cắt |
| Shell injection và môi trường | PASS; đường dẫn chứa dấu cách/chuỗi shell vẫn là một đối số; BASH_ENV/RESTIC_PASSWORD không được chuyển; operation ngoài allowlist bị từ chối |
| Phân trang/sanitize | PASS; limit/offset bị chặn ngoài ngưỡng, tham số lệnh/path tùy ý bị từ chối; raw detail/stderr/trường thừa không được trả |
| Không có endpoint ghi | PASS; backup/restore/configure/schedule-enable qua HTTP không tồn tại |
| API đọc trên Restic thật | PASS; gọi lặp status/snapshots/audit/schedule, hash config/audit/cấu hình kho và snapshot list giữ nguyên |
| Nguồn bị xóa | PASS; status vẫn trả phần nguồn thiếu và phần kho đọc được |
| Server HTTP thật + restart | PASS; chỉ bind127.0.0.1 cổng tạm, login qua HTTP, restart giữ phiên SQLite, logout hủy thật; server thử đã dừng |

Một lỗi race trong **bài test** đã được sửa: ngay sau SIGKILL, `/proc/PID/stat` có thể biến mất trong lúc đọc hoặc còn trạng thái trước khi hệ điều hành xử lý tín hiệu. Phép kiểm chứng hiện chờ có giới hạn tối đa một giây để xác nhận không còn tiến trình chạy; không bỏ phép khẳng định và vẫn kiểm tra tiến trình không liên quan còn sống. Adapter không dùng pkill toàn hệ thống.

## Giới hạn môi trường và phần chưa kiểm chứng

- Trong sandbox, TestClient/AnyIO bị treo ở giao tiếp đánh thức event loop từ thread; một ca đơn lẻ chạy ngoài sandbox đã đạt, sau đó bộ backend đầy đủ chạy ngoài sandbox. Không sửa hệ thống để vượt hạn chế này.
- Bộ test hiện có **một cảnh báo bên thứ ba**: Starlette thông báo dùng HTTPX với TestClient sắp bị thay bằng HTTPX2. Đây là cảnh báo tương thích tương lai; các bản đã khóa vẫn qua test. Không đổi thư viện/hạ bảo vệ chỉ để che cảnh báo.
- Chưa kiểm chứng Python 3.12/3.13 bằng chạy đầy đủ; chỉ Python 3.14.4. Cần chạy lại lock/test nếu đổi runtime/kiến trúc máy.
- Chưa kiểm chứng HTTPS/TLS thật, reverse proxy, trình duyệt tự động hoặc triển khai public. Chỉ cookie HTTPS được kiểm tra bằng TestClient; HTTP loopback được kiểm tra thật. HTML/JavaScript login được phục vụ thật nhưng chưa kiểm thử giao diện bằng công cụ trình duyệt tự động.
- Chưa bật/chạy timer thật ở đợt này; API chỉ đọc trạng thái unit chung tài khoản. Status có thể trả 207 nếu bus không sẵn sàng, schedule trả 502 kèm mã CLI; không gọi đó là fresh/success của backup.
- Không có dashboard đầy đủ, thao tác ghi kho/config/timer qua web, worker, AI/API key, Docker/cloud/SFTP/email. Đây là giới hạn chủ động đợt 1, không phải phần bắt buộc bị bỏ dở.
- Phân trang snapshot là sau khi CLI trả danh sách trong giới hạn 4 MiB, không đọc vô hạn. Audit chỉ cửa sổ log hiện tại; không nhận là toàn bộ lịch sử. Hạn chế một admin local, không phải giải pháp public nhiều người dùng.
- Runtime web trong `/tmp` của test có thể bị dọn; không sao chép DB/token vào Git để giữ bằng chứng. Bản sao cùng ổ và mất password Restic vẫn có các giới hạn trong README gốc.

## Tệp thêm/sửa và tài liệu vận hành

Thêm cây `web/` gồm app/settings/database/models/security/schema, routes auth/read, adapter subprocess, trang login tối giản, lệnh quản trị, test, probe HTTP, pyproject/lock, settings mẫu và README tiếng Việt.

Sửa tối thiểu: `.gitignore`, `lib/cli.sh` (snapshots không ghi audit), `scripts/verify.sh` (bỏ qua venv khi tìm Bash), `README.md`, `docs/TEST-RESULTS.md`; thêm tài liệu này. Không sửa nghiệp vụ backup/restore/retention hoặc lịch mặc định.

Lệnh từng bước chuẩn bị môi trường, tạo kho demo, settings, database, admin, chạy server, kiểm tra API, dừng/chạy lại và thu hồi phiên nằm trong [web/README.md](../web/README.md). Không đưa mật khẩu thật vào lệnh hoặc lịch sử shell. Các log kiểm chứng tạm ở `/tmp/backupctl-web-*-tests*.log`; chúng không được commit hoặc nhận là dữ liệu backup cá nhân.
