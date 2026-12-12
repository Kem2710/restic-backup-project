# Backend, dashboard và hàng đợi sao lưu — đợt 1–7

Đã có demo/database/admin thì không chạy lại phần khởi tạo bên dưới. Đợt 7 cung cấp [triển khai web/worker bằng systemd user](../docs/DEPLOYMENT-SYSTEMD-USER.md), [nghiệm thu vận hành](../docs/OPERATIONS-ACCEPTANCE.md), [timer đúng phạm vi và hoàn nguyên](../docs/TIMER-ACCEPTANCE.md), [kết quả kiểm thử](../docs/STAGE7-TEST-RESULTS.md). Hai unit mới là `backupctl-web.service` và `backupctl-worker.service`; bộ cài không tự start/enable hoặc sửa DB/settings. Nghiệm thu AI thật thành công tạm hoãn.

Phần web của đề tài **Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

Backend là lớp xử lý yêu cầu HTTP phía server. Đợt 1 dùng FastAPI/Pydantic, SQLite/SQLAlchemy và một adapter (lớp chuyển tiếp) gọi Bash CLI có sẵn. Không viết lại nghiệp vụ Restic bằng Python, không lưu cấu hình backup vào SQLite. Snapshot là bản ghi dữ liệu tại một thời điểm; audit là nhật ký tác vụ; session là phiên đăng nhập; CSRF là yêu cầu giả mạo từ website khác, được chặn bằng token và Origin (nguồn website gồm giao thức, host, cổng).

Đợt 2 đã thêm dashboard tiếng Việt với `/dashboard`, `/snapshots`, `/audit`, `/schedule` và nâng cấp `/login`. Xem [hướng dẫn dashboard và demo bền vững](../docs/DASHBOARD.md), [kết quả kiểm thử giao diện](../docs/DASHBOARD-TEST-RESULTS.md). Phần hướng dẫn demo `/tmp` bên dưới là cách thử ngắn hạn từ đợt 1; để giữ qua reboot, ưu tiên công cụ `scripts/prepare-web-demo.sh`. Mặc định chỉ lắng nghe `127.0.0.1:8000`. Không bật CORS (cơ chế cho phép website khác đọc API), tắt tài liệu tương tác `/docs`, `/redoc`, `/openapi.json`.

Đợt 3 thêm `/jobs`, migration có phiên bản, `backup-db`, `migrate-db`, worker foreground và API backup có xác nhận/idempotency. **Mặc định vẫn chỉ xem.** Dùng lại runtime/admin: đọc [hướng dẫn nâng cấp an toàn và hai terminal](../docs/WEB-JOBS.md) trước khi chạy; kết quả tại [nghiệm thu đợt 3](../docs/WEB-JOBS-TEST-RESULTS.md). Các API đọc và hướng dẫn xác thực bên dưới giữ tương thích.

Đợt 4 thêm **Xem file** trong Snapshot và restore toàn bộ/chọn mục bằng cùng worker. `allow_restore_jobs=false` độc lập với quyền backup. Schema 4 chỉ thêm bảng restore, không sửa bảng chứa backup jobs. Dùng lại demo/admin theo [hướng dẫn nâng cấp và khôi phục](../docs/WEB-RESTORE.md); [nghiệm thu đợt 4](../docs/WEB-RESTORE-TEST-RESULTS.md). Không tự migration hoặc bật quyền trên runtime đang dùng.

Đợt 5 thêm `/policy`, xem trước retention, quản trị lịch chỉ khi chứng thực đúng phạm vi và check hai chế độ qua worker chung. Schema của đợt này là **5**, ba quyền quản trị mới mặc định tắt. Với demo/admin đang dùng, ưu tiên [hướng dẫn nâng cấp, hai terminal và hoàn nguyên đợt 5](../docs/WEB-MANAGEMENT.md); [kết quả kiểm thử mới](../docs/WEB-MANAGEMENT-TEST-RESULTS.md). Các phần tạo demo/khởi tạo tài khoản bên dưới chỉ dành cho cài mới, không chạy lại để nâng cấp.

Đợt 6 thêm AI hỗ trợ có xác nhận trong chi tiết tác vụ, trang `/ai-analysis`, SDK chính thức google-genai và schema **6** bổ sung. Quyền AI mặc định tắt, key chỉ đọc từ file riêng và model cấu hình phía server. Không tự gọi khi mở trang hoặc tác vụ lỗi. [Nâng cấp, key/model và vận hành](../docs/WEB-AI.md), [nghiệm thu bằng provider giả và Restic/Chrome thật](../docs/WEB-AI-TEST-RESULTS.md). Chưa nghiệm thu Gemini thật nếu chưa có lần gọi do người dùng xác nhận.

## 1. Chuẩn bị môi trường riêng

Chạy từ thư mục gốc project, bằng tài khoản thường; không sudo/apt trong đợt này. Cần Python **3.12–3.14** có venv, Bash/Restic/jq và các công cụ CLI đã có. Nếu thiếu Python venv, dừng và nhờ người dùng/quản trị chuẩn bị; ứng dụng không tự sửa hệ thống.

```bash
cd /home/tranvanvu/restic-backup-project
python3 -m venv web/.venv
web/.venv/bin/python -m pip install --no-cache-dir -r web/requirements.lock
web/.venv/bin/python -m pip check
export PYTHONPATH="$PWD/web"
```

`web/.venv` là virtual environment (môi trường Python riêng). Không cài package vào Python hệ thống. `requirements.lock` khóa cả dependency trực tiếp và gián tiếp đã kiểm chứng; `pyproject.toml` mô tả package và phiên bản trực tiếp. Không chạy `pip freeze` ở Python hệ thống rồi thay lock. Phiên bản kiểm thử: Python 3.14.4, FastAPI 0.165.0, Pydantic 2.14.4, pydantic-settings 2.16.3, SQLAlchemy 2.0.58, argon2-cffi 25.1.0, Uvicorn 0.54.0; xem [kết quả](../docs/WEB-TEST-RESULTS.md).

## 2. Tạo kho demo riêng, không sửa dữ liệu đang dùng

Nếu chỉ xem trạng thái kho của bạn, hãy tự chọn settings đúng phạm vi sau khi đọc phần 6. Các lệnh sau **chỉ dùng kho demo mới**:

```bash
umask 077
project_dir=$PWD
demo_output=$(mktemp /tmp/backupctl-web-demo-output.XXXXXX)
bash scripts/demo.sh | tee "$demo_output"
test "${PIPESTATUS[0]}" -eq 0
demo_dir=$(sed -n 's/^Demo workspace: //p' "$demo_output")
test -f "$demo_dir/config.json"
web_runtime=$(mktemp -d /tmp/backupctl-web-runtime.XXXXXX)
export BACKUPWEB_SETTINGS="$web_runtime/settings.json"
export BACKUPWEB_DEMO_DIR="$demo_dir"
export BACKUPWEB_PROJECT_DIR="$project_dir"
export BACKUPWEB_RUNTIME_DIR="$web_runtime"
web/.venv/bin/python - <<'PY'
import json
import os
from pathlib import Path

settings = {
    "cli_path": str(Path(os.environ["BACKUPWEB_PROJECT_DIR"]) / "backupctl.sh"),
    "bash_path": "/usr/bin/bash",
    "restic_path": "/usr/bin/restic",
    "account_home": str(Path.home()),
    "backup_config": str(Path(os.environ["BACKUPWEB_DEMO_DIR"]) / "config.json"),
    "backup_state": str(Path(os.environ["BACKUPWEB_DEMO_DIR"]) / "state/backupctl"),
    "runtime_dir": os.environ["BACKUPWEB_RUNTIME_DIR"],
    "origin": "http://127.0.0.1:8000",
    "cookie_secure": False,
}
Path(os.environ["BACKUPWEB_SETTINGS"]).write_text(json.dumps(settings, indent=2) + "\n")
print("Settings:", os.environ["BACKUPWEB_SETTINGS"])
PY
```

Script demo Bash tạo hai snapshot bằng Restic thật, restore/đối chiếu ở `/tmp`, không cài/bật/thay lịch timer. Thư mục runtime web quyền 700; settings vừa tạo theo umask 077, không có mật khẩu. Database mặc định của ví dụ là `$web_runtime/auth.sqlite3`. Không tự đọc/in nội dung password file Restic. `/tmp` có thể bị dọn; muốn giữ demo qua khởi động lại phải đặt dữ liệu vào vị trí riêng thích hợp, giữ mật khẩu an toàn.

## 3. Khởi tạo database và quản trị viên

Giữ cùng terminal có `PYTHONPATH` và `BACKUPWEB_SETTINGS` vừa đặt:

```bash
web/.venv/bin/python -m app.manage init-db
web/.venv/bin/python -m app.manage create-admin
```

Nhập tên quản trị viên và mật khẩu kín hai lần; tối thiểu 12 ký tự, tối đa 1024 byte UTF-8. Không có tài khoản/mật khẩu mặc định. Không truyền mật khẩu trong lệnh, biến môi trường hoặc shell history (lịch sử lệnh). `create-admin` cần terminal có nhập kín, không nhận pipe chứa mật khẩu. SQLite chỉ cho một admin; lệnh tạo lại bị từ chối.

Mật khẩu được băm Argon2id bằng `argon2-cffi`, không tự thiết kế hàm băm. Cookie chỉ có token ngẫu nhiên 256 bit; database giữ SHA-256 của token, user ID và hạn dùng. Token không nằm dạng rõ trong database. CSRF token được suy ra bằng HMAC-SHA256 từ token phiên, không cần file khóa ký bổ sung. Đây là dùng thuật toán chuẩn của thư viện hệ thống, không dùng SHA-256 để băm mật khẩu. Database cùng dữ liệu băm là thông tin nhạy cảm, vẫn phải bảo vệ quyền file.

## 4. Chạy và kiểm tra từng API

```bash
web/.venv/bin/python -m app.manage serve
```

Mở **http://127.0.0.1:8000/login**, nhập tài khoản vừa tạo. Không đổi sang `localhost` nếu settings đang dùng origin `127.0.0.1`; Origin phải trùng tuyệt đối. Sau đăng nhập, các liên kết trên trang mở API chỉ đọc:

- `http://127.0.0.1:8000/api/status`
- `http://127.0.0.1:8000/api/snapshots?limit=10&offset=0`
- `http://127.0.0.1:8000/api/audit?limit=10&offset=0`
- `http://127.0.0.1:8000/api/schedule`

`GET /healthz` chỉ trả `{"status":"ok"}`, không gọi backup hoặc tiết lộ đường dẫn. Chưa đăng nhập, các API quản trị trả **401**. Không có đăng ký công khai hay vai trò khác. Các API backup, restore, chính sách và điều khiển lịch đã được bổ sung ở các đợt sau; từng quyền ghi mặc định tắt và cần được bật chủ động như mô tả trong phần settings.

Để kiểm tra có thứ tự bằng một terminal khác, đặt **đúng đường dẫn settings đã in ở bước 2** (không phải mật khẩu):

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="/tmp/backupctl-web-runtime.REPLACE/settings.json"
web/.venv/bin/python web/tools/probe.py
```

`probe.py` hỏi mật khẩu kín, thử 401 trước đăng nhập, lấy CSRF, login, xem phiên, gọi cả bốn API, logout và kiểm tra 401 trở lại. Script không in/lưu cookie, CSRF hay mật khẩu. Nó in dữ liệu quản trị đã chọn từ CLI; hãy dùng trên kho demo khi trình chiếu. Mỗi lần probe tính một lần thử đăng nhập trong giới hạn bên dưới.

Giao thức nếu tự viết client HTTP: trước hết `GET /api/auth/csrf` để nhận cookie phiên chờ và `csrf_token`; sau đó `POST /api/auth/login` với JSON `username`, `password`, cùng cookie, header `Origin` trùng settings và `X-CSRF-Token`. Login thành công trả token CSRF mới và thay token cookie; token cũ bị thu hồi. `GET /api/auth/session` trả username, hạn dùng và CSRF hiện tại cho client đã đăng nhập. `POST /api/auth/logout` cũng cần Origin + CSRF; nó xóa phiên thật trong SQLite, không chỉ xóa cookie trình duyệt. Không đặt token trong URL.

## 5. Hợp đồng phản hồi, lỗi và phân trang

Bốn API đọc trả envelope (lớp bao phản hồi) có `outcome`, `cli`, `data`, `error`:

```json
{
  "outcome": "partial",
  "cli": {"operation": "status", "exit_code": 70, "stderr_present": true},
  "data": {"query_exit_code": 70},
  "error": {"code": "partial_query", "message": "CLI báo lỗi truy vấn một phần."}
}
```

Ví dụ rút gọn này minh họa lớp bao; `data` thực tế của status còn có scope, nguồn, repository, snapshot, audit, freshness, systemd và warnings. `outcome=ok` chỉ nghĩa truy vấn hợp lệ, **không** nghĩa backup đầy đủ/fresh. Đọc `data.freshness.state`, `last_backup.result`, `repository.accessible`, `systemd.*` và warnings. `unknown`, `overdue`, `incomplete`, timer disabled/inactive được giữ nguyên, không đổi thành success giả.

| HTTP | Diễn giải |
|---|---|
| 200 | Truy vấn hợp lệ; có thể có cảnh báo nghiệp vụ |
| 207 | Chỉ riêng `status` mã CLI 70 có báo cáo JSON hợp lệ: trả phần đọc được và thông tin lỗi |
| 401 | Chưa đăng nhập, sai mật khẩu hoặc phiên hết hạn/đã thu hồi |
| 403 | Origin/CSRF sai, yêu cầu cross-site (khác website) |
| 413 / 422 | Body vượt 16 KiB / schema hoặc tham số sai |
| 429 | Giới hạn thử đăng nhập hoặc phiên chờ |
| 502 | CLI thất bại, JSON/schema sai hoặc vượt giới hạn đầu ra; `data=null`, không biến thành danh sách rỗng |
| 503 | Executable không sẵn sàng, không spawn được hoặc adapter bận |
| 504 | CLI timeout; nhóm tiến trình do adapter tạo đã bị dừng |

Mã CLI gốc nằm riêng ở `cli.exit_code`; lỗi adapter ở `error.code`; trạng thái nghiệp vụ nằm trong `data`. Status mã 70 nhưng JSON sai vẫn là 502, không phải báo cáo một phần. Schedule lỗi truy vấn không có hợp đồng trả một phần nên trả 502. Timer disabled/inactive được CLI truy vấn thành công trả 200. Thông báo raw stderr và stdout không được đưa vào HTTP/log; adapter giữ riêng trong đối tượng nội bộ để xử lý, chỉ chuyển các trường được schema (quy tắc dữ liệu) cho phép. Không trả stack trace (chi tiết ngăn xếp lỗi), hash mật khẩu, token phiên, đường dẫn password file hoặc `detail` audit tùy ý qua API đọc.

Snapshot: `limit` 1..200, mặc định 50; `offset` 0..10000; sắp mới nhất trước theo mốc thời gian thật. CLI lấy toàn bộ danh sách trong giới hạn đầu ra rồi API phân trang; không phải phân trang ở Restic, không phù hợp kho khổng lồ.

Audit: đọc `logs --json --lines audit_window` (mặc định 1000, tối đa 10000), **file log hiện tại**, mới nhất trước; limit/offset như snapshot, có `available`, `has_more`, `scope`. Không khẳng định hết lịch sử khi cửa sổ đã giới hạn hoặc log đã xoay. Status Bash vẫn đọc log xoay theo nghiệp vụ riêng. Một dòng audit sai làm truy vấn lỗi, không âm thầm bỏ dòng hoặc trả log rỗng. Các sự kiện không có dữ liệu thật được trả danh sách rỗng **chỉ khi CLI mã 0** và JSON Lines thực sự rỗng.

## 6. Settings, runtime và ranh giới quyền

`Settings` dùng Pydantic. Giá trị mặc định theo tài khoản OS (`pwd`), không lấy HOME tùy ý của request:

| Trường | Mặc định/ý nghĩa |
|---|---|
| `cli_path` | `backupctl.sh` trong project hiện tại |
| `bash_path`, `restic_path` | `/usr/bin/bash`, `/usr/bin/restic` |
| `account_home` | Home của tài khoản OS chạy backend |
| `backup_config` | `$HOME/.config/backupctl/config.json`, vẫn là nguồn cấu hình backup duy nhất |
| `backup_state` | `$HOME/.local/state/backupctl`; phải kết thúc bằng `backupctl` để ánh xạ XDG_STATE_HOME |
| `runtime_dir` | `$HOME/.local/share/backupctl-web`, ngoài mã nguồn/Git/nguồn/kho/password/state backup |
| `database_path` | `runtime_dir/auth.sqlite3`, phải là con trực tiếp của runtime |
| `origin`, `cookie_secure` | `http://127.0.0.1:8000`, false |
| `allow_backup_jobs` | `false`; phải bật chủ động để enqueue backup |
| `allow_ai_analysis` | `false`; quyền gửi phân tích độc lập, luôn xem trước/xác nhận |
| `ai_key_file`, `ai_model` | `null`, `""`; file key riêng và model cụ thể, không tự chọn |
| `ai_timeout_seconds` | 45; 1–120 giây |
| `ai_input_limit_bytes`, `ai_output_limit_bytes` | 16384, 24576; xem giới hạn đầy đủ trong WEB-AI.md |
| `ai_max_output_tokens` | 2048; tối đa 4096 |
| `ai_concurrency`, `ai_requests_per_hour` | 1 lượt đồng thời, 6 lượt/giờ trong cùng DB |
| `allow_policy_changes` | `false`; sửa ngưỡng và bốn giá trị retention qua Bash |
| `allow_schedule_control` | `false`; điều khiển lịch sau khi xác minh unit, không chiếm unit khác |
| `allow_maintenance_jobs` | `false`; check hai chế độ và xem trước retention |
| `maintenance_timeout_seconds` | 7200; 1–86400 giây cho bảo trì qua worker |
| `management_timeout_seconds` | 120; 1–600 giây cho đổi chính sách/lịch |
| `maintenance_result_limit_bytes` | 4 MiB; 1 KiB–16 MiB danh sách retention đã lọc |
| `allow_restore_jobs` | `false`; quyền khôi phục độc lập với backup |
| `restore_timeout_seconds` | 3600; timeout restore riêng 0,5–86400 giây |
| `snapshot_max_nodes` | 20000; giới hạn cây trước phân trang tại adapter |
| `backup_timeout_seconds` | 3600; timeout ghi riêng 0,5–86400 giây |
| `worker_stale_seconds` | 15; heartbeat cũ không chứng minh tiến trình đã chết |
| `session_hours` | 8 giờ, không gia hạn khi chỉ đọc API |
| `login_attempts`, `login_window_seconds` | 8 lần thử trong 300 giây, gồm cả lần thành công, dùng chung một tài khoản/ứng dụng |
| `cli_timeout_seconds` | 30 giây mỗi lệnh, có thể 0.1..300 |
| `cli_output_limit_bytes` | Tổng stdout + stderr 4 MiB, có thể 1 KiB..16 MiB |
| `cli_concurrency` | 2 truy vấn CLI đồng thời, tối đa 4; đợi slot tối đa 5 giây |
| `audit_window` | 1000 dòng log hiện tại |

Có thể đặt JSON settings riêng bằng `BACKUPWEB_SETTINGS=/absolute/settings.json`; JSON chỉ phía server, không nhận qua HTTP. Nếu không có file, dùng biến `BACKUPWEB_CLI_PATH`, `BACKUPWEB_BACKUP_CONFIG`, v.v. hoặc mặc định. Giá trị trong file JSON có ưu tiên hơn env cùng trường. Không tự source `.env`; file mẫu [`settings.example.json`](settings.example.json) không chứa secret (bí mật). Không copy ví dụ còn placeholder rồi cho rằng đã chạy được.

Runtime chuyên biệt phải thuộc tài khoản hiện tại, quyền 700. Database thường quyền 600, không symlink (liên kết tượng trưng) hoặc hardlink (liên kết cứng); journal SQLite dùng quyền file database. Nếu runtime/file cũ có quyền rộng, ứng dụng từ chối thay vì sửa quyền thư mục cá nhân tùy tiện. Chuẩn bị đúng thư mục riêng và quyền khi bạn chủ động chạy. Bản kiểm tra layout có đọc đường dẫn từ JSON cấu hình để tránh runtime chồng lấn dữ liệu backup, **không** đọc nội dung password file và không sao chép cấu hình sang DB.

Không cần secret ký phiên riêng: phiên nằm server-side (phía server), token ngẫu nhiên chỉ giữ ở cookie, hash trong SQLite. Argon2 hash và token hash vẫn là dữ liệu nhạy cảm. `.gitignore` chặn `.venv`, database/journal, `.env`, session, runtime, log và private key. `.gitignore` không loại file đã tracked (theo dõi bởi Git): nếu bạn phát hiện file nhạy cảm đã tracked, bỏ theo dõi đúng file và thay secret bị lộ; không chỉ thêm ignore. Trong workspace kiểm chứng, Git metadata không hợp lệ nên chưa kiểm kê được file tracked; không khởi tạo/reset/commit/push thay bạn.

Adapter gọi `asyncio.create_subprocess_exec` với mảng đối số, `shell=False`, đường dẫn executable/config do settings server quyết định. Adapter đọc dùng các lệnh cố định: `status --json`, `snapshots --json`, `logs --json --lines N`, `schedule status --json`, duyệt file snapshot, `policy show --json`, `schedule inspect` và preview giờ/phút. Các lệnh ghi/bảo trì đi qua worker và danh sách đối số cho phép riêng; xem tài liệu đợt 5. Không nhận shell command/path/Restic flags từ request. HOME/XDG, PATH và Restic executable được đặt rõ; không kế thừa BASH_ENV, RESTIC_PASSWORD*, PYTHONPATH hay secret môi trường. User bus chỉ là bus của UID hiện tại dưới `/run/user/UID`; không nhận địa chỉ DBus tùy ý. Chạy đúng tài khoản sở hữu config/state, không sudo.

Mỗi subprocess có session/process group riêng (nhóm tiến trình riêng). Timeout, vượt đầu ra hoặc hủy coroutine đều kill nhóm đó và chờ tiến trình; không pkill toàn máy hoặc kill Restic không liên quan. Code không gọi unlock. Dùng tiến trình con thông thường của CLI; tiến trình cố ý tự thoát nhóm/session không thuộc mô hình tin cậy của adapter. CLI do server quản lý, không phải code tùy ý của request.

Dừng cưỡng bức truy vấn có thể để lại khóa Restic chưa được dọn. Ứng dụng không tự xóa khóa đó; khi gặp mã CLI 11, kiểm tra tác vụ đang chạy và xử lý theo quy trình Restic thay vì mặc định unlock. Chỉ tăng timeout ở settings server khi phù hợp kích thước kho.

API đọc không append audit backup hoặc tạo snapshot. Chỉnh nhỏ ở Bash: `snapshots` không còn ghi audit khi xem; vẫn giữ validation/flock/khóa riêng Restic. Restic có thể tạo cache/khóa đọc bình thường; đây không phải ghi dữ liệu backup. Database phiên/rate-limit của web vẫn thay đổi khi login/logout/lấy phiên chờ CSRF; không ghi kho/config/audit backup.

## 7. Cookie, HTTPS và đăng nhập lại

Cookie HttpOnly (JavaScript không đọc được cookie), SameSite=Strict, không có Domain, path `/`. Trên HTTP localhost phải `cookie_secure=false`, nếu ép Secure cookie sẽ không dùng được như mong đợi. Khi sau này dùng HTTPS local qua reverse proxy (máy chủ chuyển tiếp kết thúc TLS) phải đặt origin `https://...` và `cookie_secure=true`, giữ upstream chỉ loopback và cấu hình TLS đúng; **chưa triển khai HTTPS/public trong đợt này**. Chỉ đổi cờ Secure không tự tạo HTTPS. `serve` chỉ bind 127.0.0.1; không có tùy chọn 0.0.0.0/public. Dùng cùng origin chuẩn để kiểm tra; không bật wildcard CORS hoặc tin X-Forwarded-For từ client.

Giới hạn thử đăng nhập lưu SQLite nên đổi cookie/restart server không xóa giới hạn. Dùng giới hạn toàn cục phù hợp một admin local, có thể làm chính bạn phải đợi 5 phút khi thử quá nhiều; không phải hệ chống tấn công public. Phiên chờ tối đa 256, hết hạn sau 10 phút. Phiên xác thực có hạn tuyệt đối 8 giờ mặc định và thu hồi được:

```bash
web/.venv/bin/python -m app.manage revoke-sessions
```

Lệnh thu hồi mọi phiên web, không đổi password Restic hoặc snapshot. Không cung cấp endpoint đăng ký/reset mật khẩu/multi-role. Không có tài khoản mặc định để “khôi phục” khi quên mật khẩu web.

## 8. Dừng, chạy lại và kiểm thử

Dừng server foreground bằng **Ctrl+C**. Để chạy lại, giữ file runtime cũ, đặt lại hai biến môi trường nếu mở terminal mới:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="/tmp/backupctl-web-runtime.REPLACE/settings.json"
web/.venv/bin/python -m app.manage serve
```

Không cần init-db/create-admin lại mỗi lần. Phiên và giới hạn login còn trong SQLite, hạn phiên không kéo dài do restart. Không tự cài/bật service hệ thống.

Chạy test từ project root:

```bash
bash scripts/verify.sh
web/.venv/bin/python -m ruff check web
web/.venv/bin/python -m ruff format --check web
web/.venv/bin/python -m pytest -c web/pyproject.toml -m 'not integration and not live_http' -q
web/.venv/bin/python -m pytest -c web/pyproject.toml -m integration -q
web/.venv/bin/python -m pytest -c web/pyproject.toml -m live_http -q
web/.venv/bin/python -m pip check
```

Test không cần server đang chạy sẵn. Bộ browser tạo server riêng, dùng Chrome đã cài và Playwright; có thể chạy riêng bằng `web/.venv/bin/python -m pytest -c web/pyproject.toml -m browser -q`.  Test fake CLI kiểm tra parser, lỗi, timeout/kill cây tiến trình, env và injection (chèn lệnh); test SQLite/auth dùng DB tạm thật. Test `integration` dùng Bash và Restic thật với kho, config, state, DB riêng trong `/tmp`; đối chiếu hash config/audit và snapshot trước/sau API. Không điều khiển systemd thật; có thể đọc trạng thái và nhận báo cáo một phần nếu user bus không truy cập được. Nếu thiếu Restic, ca integration được đánh dấu skip và phải báo rõ, không thay bằng mock rồi nhận là đã chạy thật. Đọc giới hạn môi trường và kết quả cụ thể ở [WEB-TEST-RESULTS.md](../docs/WEB-TEST-RESULTS.md).

## 9. Cấu trúc, giới hạn và đợt sau

```text
web/app/main.py                 app factory, bảo vệ HTTP và vòng đời
web/app/settings.py             cấu hình server Pydantic
web/app/database.py, models.py  SQLite/SQLAlchemy, file runtime riêng
web/app/security.py             Argon2id, phiên băm, CSRF, rate-limit
web/app/manage.py               init-db, create-admin, backup-db, migrate-db, review-job, worker, serve
web/app/services/cli_adapter.py adapter bất đồng bộ với allowlist
web/app/schemas.py              chọn/kiểm tra dữ liệu phản hồi
web/app/routes/                 auth và bốn API đọc
web/app/templates/              template Jinja2 cho login và bốn trang quản trị
web/app/static/                 CSS, JavaScript thuần, Bootstrap/font/icon local
web/tools/probe.py              kiểm tra HTTP không lộ mật khẩu/token
web/tests/                     mock/fake CLI và tích hợp kho thật
web/pyproject.toml              phiên bản trực tiếp, lint/test
web/requirements.lock          toàn bộ phiên bản đã kiểm chứng
web/settings.example.json      mẫu server, không có secret
```

Có bốn trang theo dõi, trang Tác vụ và quản lý phiên. Đợt 3 cho backup qua hàng đợi/worker khi chủ động bật setting; đợt 4 thêm duyệt file/restore vào target mới; đợt 5 thêm chính sách/lịch được xác minh/check/retention preview; đợt 6 có AI hỗ trợ với SDK/key riêng và quyền mặc định tắt; chưa có AI tự vận hành, retention apply, Docker, cloud/SFTP/email hoặc xuất bản công khai. SQLite giữ xác thực và job; mất SQLite sẽ mất tài khoản/phiên/lịch sử yêu cầu web, không mất snapshot Restic. Bản sao cùng ổ không chống hỏng ổ; phải giữ password Restic riêng và diễn tập restore. File đang đổi không đảm bảo trạng thái ứng dụng nhất quán, không sao lưu trực tiếp database đang chạy bằng bản này.

Đợt 2 là giao diện đọc; đợt 3 đã thêm backup qua worker theo [thiết kế và vận hành](../docs/WEB-JOBS.md). Đợt 6 đã thêm AI hỗ trợ có xác nhận theo WEB-AI.md; không có thao tác quản trị giả.

Nguồn chính thức: [FastAPI và async](https://fastapi.tiangolo.com/async/), [Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/), [SQLAlchemy SQLite](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html), [argon2-cffi](https://argon2-cffi.readthedocs.io/en/stable/howto.html), [Python asyncio subprocess](https://docs.python.org/3/library/asyncio-subprocess.html). Các thư viện giữ nguyên giấy phép và quyền tác giả; không coi là mã nhóm tự viết.
