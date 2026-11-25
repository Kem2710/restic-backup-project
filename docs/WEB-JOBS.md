# Sao lưu từ web qua hàng đợi SQLite — đợt 3

**Cập nhật đợt 6:** schema mới nhất là **6**, chỉ bổ sung lưu trữ AI; hướng dẫn nâng cấp demo/admin hiện có và quyền AI riêng tại [WEB-AI.md](WEB-AI.md). Các phần mô tả schema 3/4/5 bên dưới ghi lại thiết kế từng đợt, không yêu cầu hạ DB hoặc chạy lại khởi tạo.

**Cập nhật đợt 5:** phiên bản **5** đã thêm bảng quản trị và một hàng đợi logic chung ba bảng. Khi nâng cấp demo/admin cũ, dùng [hướng dẫn đợt 5](WEB-MANAGEMENT.md); phần mô tả schema 3/4 bên dưới ghi lại thiết kế tại thời điểm triển khai và không yêu cầu hạ phiên bản DB.

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

Đợt 3 thêm **job** (bản ghi yêu cầu tác vụ bền vững) và **worker** (tiến trình riêng lấy yêu cầu để thực hiện). FastAPI chỉ xác thực, xác nhận cấu hình và ghi SQLite; Bash/Restic vẫn thực hiện toàn bộ nghiệp vụ sao lưu. Khả năng ghi mặc định tắt. Không thêm framework giao diện, Redis hoặc Celery.

Đây là nền thiết kế đợt 3. Đợt 4 đã thêm duyệt file và restore với schema 4 chỉ bổ sung bảng, dùng chung worker; xem [WEB-RESTORE.md](WEB-RESTORE.md). Lệnh `migrate-db` hiện nâng tới phiên bản 4, giữ nguyên bảng và lịch sử backup; các bước sao lưu và chạy lại demo bên dưới vẫn áp dụng.

## Dùng lại demo và quản trị viên hiện có

Không chạy lại công cụ tạo demo, `init-db` hoặc `create-admin` để nâng cấp. Chọn đúng `settings.json` của demo đang dùng, không thay bằng runtime mặc định. Ví dụ demo trong ảnh người dùng cung cấp:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
```

Dừng server web cũ bằng Ctrl+C trước nâng cấp. Nếu có worker, dừng và chờ nó thoát trước khi migration (nâng phiên bản cấu trúc database). Không xóa file khóa, database hoặc phiên đăng nhập. Chạy bằng tài khoản thường, không sudo.

### Sao lưu SQLite nhất quán rồi nâng schema

```bash
umask 077
db_backup_dir=$(mktemp -d "$HOME/backupctl-web-db-backup.XXXXXX")
web/.venv/bin/python -m app.manage backup-db --output "$db_backup_dir/auth-before-stage3.sqlite3"
web/.venv/bin/python -m app.manage migrate-db
```

Chỉ chạy lệnh thứ hai khi lệnh sao lưu thành công. `backup-db` dùng SQLite Online Backup API (cơ chế tạo ảnh nhất quán trong lúc SQLite có thể được sử dụng), kiểm tra `PRAGMA integrity_check`, tạo file mới quyền 600 và từ chối ghi đè. Không dùng `cp` trực tiếp database đang mở. Bản sao có hash mật khẩu và dữ liệu phiên nhạy cảm: giữ ngoài project/Git, không đưa vào báo cáo hoặc ảnh.

Migration ghi phiên bản 2 cho cấu trúc xác thực chưa có bảng phiên bản; thêm `schema_migrations`, `worker_state`, `backup_jobs` và hai chỉ mục duy nhất; ghi phiên bản 3 trong cùng transaction (giao dịch nguyên tử). Không drop/recreate các bảng `admin`, `login_sessions`, `login_limit`; không xóa rate-limit (giới hạn thử đăng nhập). Chạy lại an toàn. `serve` không tự migration database cũ: các trang đọc vẫn hoạt động, API hàng đợi trả 503 `migration_required` cho đến khi nâng cấp chủ động.

### Bật backup có chủ đích

Dùng trình soạn thảo mở **đúng settings đã chọn**, bổ sung hai khóa sau vào đối tượng JSON hiện có, giữ nguyên các đường dẫn và trường khác:

```json
{
  "allow_backup_jobs": true,
  "backup_timeout_seconds": 3600
}
```

Đây là phần cần thêm, không phải toàn bộ nội dung để ghi đè settings. Nếu thiếu `allow_backup_jobs`, mặc định là `false`: POST bị chặn, không có nút “Sao lưu ngay”, sidebar vẫn “Chế độ chỉ xem”. Khi bật, sidebar ghi “Cho phép sao lưu”. Ứng dụng không tự sửa setting hoặc nâng quyền của runtime đang dùng. Web và worker phải dùng **cùng settings và database**; khởi động lại cả hai sau khi đổi settings. Tắt setting ngăn nhận yêu cầu mới; không coi thao tác này là hủy job đã nhận.

### Hai terminal

Terminal 1: thực hiện hai lệnh `export` và `cd` ở trên, sau đó:

```bash
web/.venv/bin/python -m app.manage serve
```

Terminal 2: dùng lại cùng đường dẫn settings:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
web/.venv/bin/python -m app.manage worker
```

Mở `http://127.0.0.1:8000/login`, dùng tài khoản/mật khẩu quản trị đã có. Không tạo lại admin. Nếu origin trong settings khác, dùng đúng origin đó. Worker chạy foreground (gắn với terminal), Ctrl+C dừng có kiểm soát; chưa cài service hoặc tự bật timer.

Nếu cần **demo mới riêng biệt**, công cụ sau chỉ tạo thư mục mới, không ghi đè demo cũ; nó in đúng các lệnh khởi tạo admin mới của demo mới:

```bash
bash scripts/prepare-web-demo.sh --allow-backup-jobs
```

Không có cờ này, demo mới vẫn chỉ xem. Công cụ không tự chạy web/worker hay tạo database/tài khoản. Không cần chạy lại công cụ để dùng demo cũ.

## Luồng trình diễn

1. Đăng nhập → Tổng quan. Kiểm tra “Cho phép sao lưu” và worker sẵn sàng.
2. Chọn **Sao lưu ngay**. Đọc lại đường dẫn kho và toàn bộ nguồn trong hộp xác nhận.
3. Chọn **Xác nhận sao lưu**. API ghi job rồi trả 202 ngay; không đợi Restic hoàn tất. Trang Tác vụ mở chi tiết yêu cầu.
4. Chờ badge (nhãn trạng thái) đổi từ chờ/đang chạy sang kết quả thực tế. Không có phần trăm tiến độ hoặc log trực tiếp giả.
5. Khi thành công, sao chép snapshot ID đầy đủ; chọn liên kết danh sách Snapshot trong chi tiết. Tổng quan và Snapshot đọc lại API khi mở trang nên phản ánh kết quả mới.
6. Xem Nhật ký để đối chiếu audit (nhật ký CLI) và mã thoát. Audit vẫn gồm CLI/timer; Tác vụ chỉ gồm yêu cầu từ web.

Trang Tác vụ cập nhật mỗi 5 giây khi trang kết quả hiện tại có job chờ/chạy; khi không còn job hoạt động, trở về 30 giây. Chỉ gửi một vòng đọc tại một thời điểm, lùi thời gian khi lỗi, dừng khi tab ẩn/hết phiên. Chi tiết đang mở đổi trạng thái khi có kết quả mới. Có thể tắt tự làm mới. Reload, đóng tab, mất kết nối, đăng xuất hoặc restart web không hủy job trong SQLite hay tiến trình worker.

## Hợp đồng API

Tất cả API dưới đây cần phiên quản trị. POST cần cùng Origin, CSRF (token chống yêu cầu giả mạo) và JSON đúng schema, không có trường lạ. API đọc đợt 1/2 giữ nguyên envelope (khung phản hồi).

| API | Hành vi |
|---|---|
| `GET /api/jobs/capabilities` | Khả năng ghi, kho/nguồn để xác nhận, fingerprint, worker và cờ cần đối chiếu |
| `POST /api/jobs/backup` | Body chỉ `confirmation_fingerprint`; header `Idempotency-Key` là UUID chuẩn; trả 202 cùng đối tượng job sau commit |
| `GET /api/jobs?limit=10&offset=0` | `items`, `total`, `limit`, `offset`, `worker`; limit 1–100, offset 0–10000 |
| `GET /api/jobs/{job_id}` | Chi tiết job; 404 nếu không tồn tại |

Fingerprint là dấu vân tay SHA-256 của nội dung cấu hình và định danh đường dẫn chuẩn hóa, gồm nguồn/kho và các đường dẫn liên quan; không lưu nội dung mật khẩu. Client không chọn config, repository, executable, command hoặc cờ Restic. Idempotency (tính không tạo thêm tác vụ khi gửi lại) có phạm vi người dùng + thao tác + UUID; cùng key và fingerprint trả job cũ ngay cả khi worker hiện offline. Nếu mất phản hồi, nút gửi lại dùng đúng key cũ. Key đã dùng cho fingerprint khác trả 409. Sau reload, key mới vẫn bị chặn bởi job đang hoạt động cùng phạm vi.

| Mã HTTP | Ý nghĩa |
|---|---|
| 401 / 403 | Chưa đăng nhập / sai CSRF-Origin hoặc chỉ xem (`read_only`) |
| 409 `active_job` | Cùng cấu hình/kho đã có job chờ/chạy; trả `job_id` để mở |
| 409 `configuration_changed` | Fingerprint không khớp xác nhận, phải mở lại hộp xác nhận |
| 409 `idempotency_conflict` | Key cũ dùng cho nội dung khác |
| 409 `review_required` | Có tác vụ gián đoạn chưa đối chiếu; chặn ghi mới toàn runtime |
| 422 | Body/header/phân trang sai hoặc có tham số không cho phép |
| 503 `worker_unavailable` | Worker chưa giữ khóa/không còn heartbeat mới/không sẵn sàng |
| 503 `migration_required` | Database chưa có schema hàng đợi |
| 500 | Lỗi DB/nội bộ; không đổi thành danh sách trống hoặc trả SQL/stack trace |

Job lưu ID, người yêu cầu, thời điểm, trạng thái, config/kho/fingerprint, mã CLI, snapshot/summary đã chọn khóa, chẩn đoán hữu hạn, correlation ID (mã tương quan audit), worker/heartbeat và mốc ghi nhận đối chiếu. Không lưu cấu hình đầy đủ, mật khẩu, biến môi trường bí mật, session token, raw stdout/stderr hoặc key idempotency trong phản hồi.

## Worker, khóa và kết quả

Worker lấy `flock` riêng tại `runtime_dir/worker.lock`, chỉ một worker mỗi runtime/database. Không xóa/unlink file này. Transaction SQLite ngắn lấy khóa ghi trước khi đọc để enqueue/claim nguyên tử; chỉ mục duy nhất bảo vệ key và job `queued/running` cùng phạm vi. Không giữ transaction trong lúc Bash chạy.

Worker gọi mảng đối số cố định với `shell=False`, môi trường HOME/XDG/Restic theo settings, bỏ các biến bí mật/shell kế thừa. CLI vẫn giữ flock của kho và khóa Restic. Timeout ghi mặc định **3600 giây**, chỉnh 0,5–86400 giây; độc lập timeout 30 giây của API đọc. Heartbeat được cập nhật khoảng mỗi giây; mặc định cũ sau 15 giây (`worker_stale_seconds`, 5–120).

Trước thực thi, worker đối chiếu lại fingerprint, sau đó Bash kiểm tra hash file trước/sau nạp và hash phạm vi sau chuẩn hóa. Cấu hình đổi khiến job bị từ chối, không âm thầm dùng nguồn/kho mới. Cấu hình JSON vẫn là nguồn duy nhất; không chép cấu hình vào SQLite.

| Trạng thái | Ý nghĩa |
|---|---|
| `queued` | Đã commit, worker chưa bắt đầu |
| `running` | Đã claim và ghi thời điểm/worker; không tự đưa lại vào hàng đợi |
| `succeeded` | Mã 0, summary của chính subprocess và audit end đúng correlation/snapshot |
| `incomplete` | Mã backup 3, không coi là bản sao đầy đủ |
| `failed` | Lỗi đã xác định như cấu hình đổi, mật khẩu sai, kho bận hoặc mã CLI khác |
| `interrupted` | Bị dừng/quá hạn/mất worker hoặc chưa xác minh đủ kết quả; cần đối chiếu |

Mã 75/11 là bận/khóa; 12 là sai mật khẩu ở Restic đang kiểm chứng. Không retry (chạy thử lại) tự động, không unlock hoặc tạo job thay thế. CLI cũ vẫn dùng bình thường khi không truyền biến tương quan. Biến `BACKUPCTL_CORRELATION_ID` của worker được kiểm tra UUID và ghi vào audit start/end; snapshot ID lấy từ summary của chính stdout, không từ “snapshot mới nhất”.

Worker đọc riêng stdout/stderr đến EOF, đếm byte, giữ bộ đệm một dòng tối đa 64 KiB và summary cho phép. Vượt `cli_output_limit_bytes` chỉ đặt cờ cắt đầu ra, không giết backup; vẫn đọc tiếp để tìm summary. Chẩn đoán lưu mã lỗi, byte count, cờ đầu ra vượt ngưỡng và bằng chứng khôi phục từ audit; không giữ dòng lỗi tùy ý chứa bí mật. Lõi Bash hiện vẫn ghi JSONL backup vào thư mục tác vụ riêng rồi phát stdout khi hoàn tất; file tạm đó được dọn bởi trap của CLI khi thoát có kiểm soát. Mất điện/SIGKILL có thể để lại file tạm, không tự dọn trong đợt này.

## Gián đoạn và đối chiếu

Thiết kế dùng Linux **pidfd** (tham chiếu kernel tới đúng vòng đời tiến trình), **PDEATHSIG** (tín hiệu khi tiến trình cha chết), nhóm tiến trình riêng và fd khóa kế thừa. Không dùng PID trong DB để kill hoặc chứng minh tiến trình đã chết. Wrapper Restic giám sát pidfd của worker/cha; tiến trình thực được bảo vệ khi wrapper chết. Các con kế thừa khóa nên worker mới bị từ chối khi cây backup cũ còn giữ quyền ghi. Không gửi tín hiệu cho CLI/Restic ngoài cây do worker tạo.

Ctrl+C/SIGTERM hoặc timeout gửi SIGTERM tới nhóm thuộc job, sau 2 giây gửi SIGKILL nếu chưa kết thúc. Do bảo vệ chết theo cha, Restic cũng có thể bị kết thúc cưỡng bức khi wrapper thoát. Job ghi `interrupted` và cần kiểm tra; có thể còn khóa Restic sau ngắt cưỡng bức. Khi worker bị SIGKILL, worker mới chỉ được lấy khóa sau khi cây cũ nhả fd, rồi đối chiếu audit đúng correlation/config/kho. Có một audit end khớp và kết quả xác định thì khôi phục kết quả; nếu thiếu/không chắc chắn thì `interrupted`. **Không chạy lại job đã bắt đầu.**

Heartbeat cũ chỉ có nghĩa mất cập nhật; backup có thể vẫn đang chạy. Không xóa khóa hoặc chuyển trạng thái chỉ vì đã quá 15 giây. Còn job gián đoạn chưa được ghi nhận đối chiếu thì worker chuyển blocked (bị chặn) và không claim job khác; API không nhận job ghi mới.

Quy trình xử lý:

1. Kiểm tra terminal worker; nếu chỉ thiếu worker, khởi động lại bằng cùng settings. Worker thứ hai bị từ chối rõ vì khóa đang giữ.
2. Dừng worker và chờ thoát. Dùng CLI `logs --json` để đối chiếu `correlation_id` đúng ID job, kiểm tra snapshot ID/mã thoát và trạng thái kho. Không ghép theo thời gian hoặc lấy bản sao gần nhất.
3. Khi cây cũ đã dừng an toàn và quản trị viên đã kiểm tra, ghi nhận đối chiếu bằng lệnh dưới. Lệnh phải lấy được khóa riêng, không sửa snapshot, không chạy lại job và giữ trạng thái interrupted.

```bash
web/.venv/bin/python -m app.manage review-job --job-id UUID_CUA_JOB --acknowledge
web/.venv/bin/python -m app.manage worker
```

Thay `UUID_CUA_JOB` bằng ID đầy đủ lấy từ chi tiết, chỉ chạy lệnh worker khi review thành công. Nếu khóa vẫn bị giữ, dừng tại đó và kiểm tra tiến trình sở hữu; không xóa `worker.lock`. Nếu Restic báo khóa kho, đợi tác vụ sở hữu và đối chiếu; không có chức năng tự unlock. Xác nhận review là ghi nhận của quản trị viên, không phải hệ thống tự chứng minh file backup đã đầy đủ. Sau khi xử lý, muốn backup lại phải tạo **yêu cầu mới có xác nhận**.

## Giới hạn và kiểm chứng

Chỉ Ubuntu/Linux hỗ trợ pidfd/prctl, một tài khoản quản trị, một worker cục bộ và kho filesystem. Không chống được người cùng UID chủ động sửa DB, xóa khóa hoặc thay file giữa mọi lệnh hệ thống; tránh sửa cấu hình/symlink khi đang backup. Fingerprint không đóng băng nội dung nguồn, password file hay exclude file; việc sửa nội dung các file đó cần quản trị riêng. Audit có cửa sổ xoay vòng hữu hạn: mất bằng chứng sẽ cần đối chiếu thủ công. Job không tự xóa hoặc dọn lịch sử; chỉ phân trang khi đọc. File nguồn đang thay đổi không bảo đảm tính nhất quán ứng dụng.

Phạm vi ban đầu đợt 3 chưa có restore từ web; tính năng này đã thêm ở đợt 4. Đợt 5 đã thêm chính sách/lịch có xác minh và bảo trì qua web; đợt 6 thêm AI hỗ trợ có xác nhận. Chưa có retention apply qua web, cancel job, tự cài service worker hoặc AI vận hành hệ thống. CLI vẫn hỗ trợ các thao tác quản trị hiện có. Xem [kết quả kiểm thử thực tế](WEB-JOBS-TEST-RESULTS.md), [ảnh Tác vụ](screenshots/jobs.png), [chi tiết thành công](screenshots/job-succeeded.png), [xác nhận](screenshots/backup-confirmation.png), [mobile](screenshots/jobs-mobile.png).
