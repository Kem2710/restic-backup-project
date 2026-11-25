# Duyệt snapshot và khôi phục từ web — đợt 4

**Cập nhật đợt 6:** schema mới nhất là **6**, chỉ bổ sung lưu trữ AI; hướng dẫn nâng cấp demo/admin hiện có và quyền AI riêng tại [WEB-AI.md](WEB-AI.md). Các phần mô tả schema 3/4/5 bên dưới ghi lại thiết kế từng đợt, không yêu cầu hạ DB hoặc chạy lại khởi tạo.

**Cập nhật đợt 5:** phiên bản **5** đã thêm bảng quản trị và một hàng đợi logic chung ba bảng. Khi nâng cấp demo/admin cũ, dùng [hướng dẫn đợt 5](WEB-MANAGEMENT.md); phần mô tả schema 3/4 bên dưới ghi lại thiết kế tại thời điểm triển khai và không yêu cầu hạ phiên bản DB.

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

Đợt 4 bổ sung trình duyệt file trong snapshot (bản ghi dữ liệu tại một thời điểm) và restore (khôi phục) qua hàng đợi/worker hiện có. Worker là tiến trình riêng thực thi tác vụ; Bash/Restic tiếp tục xử lý nghiệp vụ và kiểm tra an toàn. Không tạo worker thứ hai hoặc thay kiến trúc frontend. Quyền khôi phục mặc định tắt, độc lập quyền sao lưu.

## Dùng lại demo, database và tài khoản

Không chạy lại công cụ tạo demo, `init-db`, `create-admin` hoặc xóa database/jobs. Dừng web và worker cũ bằng Ctrl+C, chờ worker thoát. Trong terminal 1 dùng đúng settings demo hiện có:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
```

Sao lưu SQLite nhất quán trước khi nâng cấp:

```bash
umask 077
db_backup_dir=$(mktemp -d "$HOME/backupctl-web-db-backup.XXXXXX")
web/.venv/bin/python -m app.manage backup-db --output "$db_backup_dir/auth-before-stage4.sqlite3"
web/.venv/bin/python -m app.manage migrate-db
```

Chỉ chạy migration (nâng cấu trúc database) khi lệnh sao lưu thành công. `backup-db` dùng Online Backup API của SQLite, kiểm tra toàn vẹn, file quyền 600 và không ghi đè; không dùng `cp` database đang mở. Bản sao chứa dữ liệu xác thực, giữ ngoài project/Git và không đưa vào báo cáo.

### Migration phiên bản 4, chỉ thêm dữ liệu quản trị

Bảng `backup_jobs` đợt 3 có CHECK constraint (ràng buộc dữ liệu) chỉ nhận `operation='backup'`. Để giữ nguyên bảng chứa lịch sử, migration **thêm bảng `restore_jobs`**, không gỡ ràng buộc bằng sửa `sqlite_master`, không drop/recreate bảng cũ và không chuyển/xóa hàng backup. Cột chung dùng cùng mô hình Python; bảng mới thêm snapshot nguồn, chế độ, mục chọn, đích, thư mục gốc và dấu vân tay yêu cầu cho idempotency (gửi lặp không tạo thêm tác vụ).

Migration thêm hai chỉ mục duy nhất cho key và phạm vi đang hoạt động của restore, ghi phiên bản 4 cùng transaction (giao dịch nguyên tử). Giữ admin, session (phiên), rate-limit (giới hạn thử đăng nhập), trạng thái worker và toàn bộ backup jobs. Chạy lại an toàn. Database đợt 2 cũng được nâng tuần tự qua cấu trúc đợt 3 trong cùng lần gọi. Server không tự migration runtime đang dùng; API jobs báo 503 `migration_required` cho đến khi người dùng nâng cấp.

Hai bảng là chi tiết lưu trữ, **một hàng đợi logic**: API liệt kê chung, worker claim yêu cầu cũ nhất giữa hai bảng trong cùng cơ chế khóa giao dịch, không chạy đồng thời backup/restore. Enqueue kiểm tra job đang chờ/chạy ở cả hai bảng dưới khóa ghi SQLite. `flock` worker, flock kho của Bash và khóa Restic vẫn giữ nguyên.

### Bật quyền khôi phục có chủ đích

Mở đúng `settings.json` ở trên, thêm các khóa vào đối tượng JSON hiện có, giữ nguyên các trường/đường dẫn khác:

```json
{
  "allow_restore_jobs": true,
  "restore_timeout_seconds": 3600
}
```

Đây là phần bổ sung, không phải toàn bộ file để ghi đè. Thiếu `allow_restore_jobs` được hiểu là `false`; `allow_backup_jobs=true` **không** cấp quyền restore. Có thể chỉ bật restore và giữ backup tắt. Sidebar phân biệt bốn trường hợp: chỉ xem, cho phép sao lưu, cho phép khôi phục, hoặc sao lưu & khôi phục. Khi restore tắt, vẫn xem file được nhưng không có nút restore.

`restore_dir` trong **cấu hình backup JSON** vẫn là nguồn duy nhất chọn thư mục nhận dữ liệu; không thêm target vào settings hay nhận đường dẫn filesystem tùy ý qua HTTP. Đích cuối cùng do server cấp: `restore_dir/web-restore-<UUID_CUA_JOB>`. Mỗi yêu cầu mới có tên mới; không dùng lại thư mục kết quả trước, kể cả thư mục trống.

Terminal 1:

```bash
web/.venv/bin/python -m app.manage serve
```

Terminal 2 dùng lại cùng settings:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
web/.venv/bin/python -m app.manage worker
```

Không chạy bằng root, không bật service/timer. Web và worker phải dùng cùng settings/DB; khởi động lại cả hai sau đổi settings. Đăng nhập tại origin đã cấu hình, thường `http://127.0.0.1:8000/login`, bằng tài khoản cũ.

## Trình diễn toàn bộ hoặc chọn một mục

1. Vào **Snapshot**, chọn **Xem file** ở đúng bản sao.
2. Trình duyệt nội dung hiển thị ID/thời gian của bản sao và đường dẫn tuyệt đối trong snapshot. Dùng breadcrumb (các cấp đường dẫn), **Mở thư mục** và **Lên cấp trên** để di chuyển.
3. Chọn **Khôi phục toàn bộ** để lấy cả snapshot; hoặc chọn nút tròn trước một file/thư mục, rồi **Khôi phục mục đã chọn**. Đường dẫn được chọn hiển thị riêng, không suy ra từ filesystem hiện tại. Không chọn riêng symlink (liên kết tượng trưng) hoặc loại đặc biệt qua web ở đợt này.
4. Đọc hộp xác nhận: snapshot nguồn cố định, thời điểm, phạm vi và thư mục gốc nhận dữ liệu. Server sẽ tạo thư mục con mới; không ghi đè nguồn.
5. Xác nhận → API commit job và trả 202 → Tác vụ hiển thị **Khôi phục**, trạng thái thật, ID nguồn, mục chọn, target và mã CLI.
6. Khi thành công, mở chi tiết và chọn **Sao chép đường dẫn kết quả**. Browser không mở file manager và không tải file/ZIP.

`latest` hoặc prefix (ID rút gọn) chỉ dùng khi truy vấn duyệt; Bash phải phân giải đúng một ID đầy đủ. URL trình duyệt đổi sang ID đầy đủ ngay sau lần đọc đầu tiên. POST restore chỉ nhận ID hexadecimal 64 ký tự. Worker dùng nguyên ID này, không phân giải lại latest; một backup mới đến sau enqueue không đổi bản sao sẽ được khôi phục.

### Cấu trúc dữ liệu dưới đích

Ví dụ đường dẫn trong snapshot là `/home/demo/data/report.txt`, target server cấp là `/home/demo/restores/web-restore-UUID`. File kết quả ở:

```text
/home/demo/restores/web-restore-UUID/home/demo/data/report.txt
```

Khôi phục một thư mục vẫn tái tạo các cấp cha dưới target; không đưa file trực tiếp vào nguồn cũ. Điều này áp dụng cả khi nguồn đã bị xóa. Tìm **đúng target của đúng job**, không tìm thư mục có thời gian gần nhất.

Đối chiếu hash (dấu kiểm tra nội dung) bằng đường dẫn thật lấy từ job:

```bash
sha256sum -- "/duong/dan/target-cua-job/home/demo/data/report.txt"
```

So với hash kỳ vọng lưu trước khi sửa/xóa nguồn hoặc với đúng phiên bản dữ liệu đã ghi nhận, không so snapshot cũ với nguồn hiện tại đã thay đổi. Bộ kiểm thử lưu SHA-256 kỳ vọng ngoài nguồn trước restore; xem [kết quả](WEB-RESTORE-TEST-RESULTS.md).

## API và giới hạn duyệt

API cần phiên quản trị. `GET /api/snapshots/{reference}/files?path=/&limit=50&offset=0` gọi **Bash `ls --snapshot … --json`**, không đọc nguồn hoặc tự giải mã định dạng kho. Đầu ra gồm metadata snapshot, `path`, `parent`, `items`, `total`, `offset`, `limit`, `has_more`, fingerprint và `limits`. Mỗi mục chỉ có đường dẫn, tên, loại và kích thước đã kiểm tra. `ls` không ghi audit; vẫn dùng khóa/read/cache thông thường của Restic và dọn thư mục tác vụ riêng.

Phân trang **ở adapter sau khi đọc toàn cây**; không tuyên bố Restic hỗ trợ phân trang phía kho. Mặc định giới hạn đầu ra đọc 4 MiB, tối đa 20.000 node (mục), timeout đọc 30 giây; `snapshot_max_nodes` chỉnh 100–100.000. Mỗi trang 1–200 mục, offset 0–100.000. Vượt đầu ra/node trả 502 `output_limit`, không trả cây bị cắt hoặc thư mục rỗng. Snapshot thiếu/prefix không duy nhất trả 404; thư mục không tồn tại trả 404; đường dẫn traversal (thành phần `..`/`.` hoặc đường dẫn không chuẩn) trả 422. Lỗi CLI/JSON khác trả lỗi rõ và mã CLI, không lộ raw stderr.

Đường dẫn có dấu cách, tiếng Việt, nháy và `[]*?` giữ nguyên như trong snapshot. Các thành phần được truyền bằng mảng đối số `shell=False`; Bash xác nhận node chính xác và escape (bảo vệ ký tự đặc biệt) mẫu Restic khi chọn một mục. Đường dẫn chứa ký tự điều khiển hoặc dài hơn 4096 ký tự chưa được hỗ trợ qua web; không âm thầm chuẩn hóa thành một mục khác.

### Tạo job restore

`POST /api/jobs/restore` cần cùng Origin, CSRF (token chống yêu cầu giả mạo), header UUID `Idempotency-Key` và body chỉ gồm:

```json
{
  "snapshot_id": "ID_DAY_DU_64_KY_TU_HEXADECIMAL",
  "confirmation_fingerprint": "FINGERPRINT_TU_API",
  "restore_mode": "all",
  "selected_path": null
}
```

Đây là mẫu minh họa, hai chuỗi cần thay bằng giá trị thực từ API. Chọn một mục dùng `restore_mode="selected"` và `selected_path` tuyệt đối, đúng nguyên văn trong snapshot. Không nhận command/executable/config/Restic flags/target. Trường lạ, chế độ sai, thiếu ID hoặc gửi latest trực tiếp bị từ chối 422. Đường dẫn chọn không tồn tại hoặc không phải file/thư mục trả 404.

Preflight (kiểm tra trước khi xếp hàng) đọc snapshot và kiểm tra mục, sau đó transaction ngắn xác nhận lại fingerprint/quyền/worker/khóa phạm vi rồi ghi job. Không giữ transaction trong khi gọi Restic. Các kiểm tra trước nhận restore được tuần tự hóa trong một server để gửi lặp đồng thời cùng key không tranh flock của truy vấn ls. Cơ chế DB vẫn là lớp bảo vệ bền vững; worker không thực thi restore trong request.

Cùng người dùng + thao tác + key + body trả lại job cũ, kể cả snapshot sau đó bị xóa hoặc worker offline. Key dùng cho nội dung khác trả 409. Backup/restore đang hoạt động cùng phạm vi trả 409 `active_job`; gián đoạn chưa đối chiếu trả 409 `review_required`; worker không sẵn sàng trả 503. API `GET /api/jobs`/`{id}` liệt kê chung, giữ trường backup cũ và thêm trường restore khi phù hợp.

## Đích, worker và bằng chứng hoàn tất

Server kiểm tra root và từng thành phần cha, từ chối symlink, thư mục hệ thống, chồng lấn nguồn hiện tại/nguồn gốc trong snapshot, kho, mật khẩu, config/exclude, state, runtime web và cây mã nguồn. Các thành phần cha không được cho nhóm/người khác ghi, ngoại trừ thư mục dùng chung có sticky bit như `/tmp`. Thư mục cha gần nhất vẫn phải thuộc tài khoản đang chạy, ghi/truy cập được và không cho nhóm/người khác ghi. Worker kiểm tra lại fingerprint và target trước chạy. Bash kiểm tra lại phạm vi, nguồn gốc snapshot, target mới, runtime và dùng `mkdir` độc quyền cho target web; không tắt guard cũ hoặc dùng `--overwrite` để vượt bảo vệ.

Không đòi nguồn hiện tại còn tồn tại để restore. Nếu cấu hình nguồn đã đổi, đường dẫn nguồn cũ trong snapshot vẫn được bảo vệ. Snapshot bị xóa sau enqueue trở thành lỗi `snapshot_or_selection_missing`, không tự chuyển sang snapshot mới.

Worker dùng timeout restore riêng mặc định 3600 giây, chỉnh 0,5–86400 bằng `restore_timeout_seconds`; không dùng timeout API đọc hoặc backup. Cùng cơ chế khóa và nhận dạng tiến trình của đợt 3, không kill cây ngoài job và không tự unlock khi gặp mã 75/11.

CLI luôn truyền `restore … --verify`. Job succeeded cần mã 0, summary hợp lệ của chính subprocess, audit end đúng action/correlation/snapshot/target/mục chọn và xác nhận verified. Byte đã khôi phục phải đủ, không có mục/byte bỏ qua. Bộ đếm `files_restored` của Restic có thể tính cả thư mục cha được tái tạo và lớn hơn `total_files`; không dùng hai số đó để dựng phần trăm tiến độ. Trường bộ đếm bằng 0 có thể bị Restic 0.18.1 lược khỏi JSON; parser xử lý theo hợp đồng này, không coi thiếu summary là thành công.

Audit dùng action `restore`, giữ mã tương quan đúng job. Restore thành công **không ghi lại mốc backup đầy đủ**, không làm bản backup quá hạn trở thành fresh (còn mới). Không ghép snapshot/audit theo thời gian gần nhau hoặc snapshot mới nhất.

## Gián đoạn và kết quả một phần

Reload/đóng trang, logout hoặc restart riêng web không hủy job. Worker đã bắt đầu không tự chạy lại sau crash. Heartbeat cũ chỉ báo mất cập nhật, không chứng minh tiến trình con đã chết. Cùng cơ chế pidfd (tham chiếu kernel tới vòng đời tiến trình), khóa kế thừa và bảo vệ chết theo cha của [đợt 3](WEB-JOBS.md).

Dừng/timeout gửi tín hiệu chỉ tới nhóm sở hữu; kết quả không xác định ghi `interrupted`, kể cả target đã xuất hiện. **Giữ nguyên thư mục một phần để đối chiếu**; không tự xóa đệ quy target, không tái sử dụng thư mục đó. Nếu worker mất dấu DB, chỉ audit verified đúng job mới đủ khôi phục trạng thái thành công; thư mục tồn tại không phải bằng chứng.

Khi còn interrupted chưa đối chiếu, chặn mọi yêu cầu ghi mới và worker không claim job khác. Quy trình:

1. Dừng worker và chờ cây cũ kết thúc/nhả khóa; không xóa khóa để vượt qua.
2. Kiểm tra chi tiết job, audit đúng correlation và nội dung/hash dưới đúng target. Không suy ra bản sao hoàn chỉnh từ sự tồn tại của một vài file.
3. Sau khi đã kiểm tra, ghi nhận bằng lệnh sau rồi mới chạy worker:

```bash
web/.venv/bin/python -m app.manage review-job --job-id UUID_CUA_JOB --acknowledge
web/.venv/bin/python -m app.manage worker
```

Chỉ chạy lệnh worker nếu review thành công. Review cần lấy được khóa riêng, giữ nguyên trạng thái interrupted và kết quả một phần; không thực thi lại job hoặc xóa target. Muốn khôi phục lại phải tạo yêu cầu mới, target UUID mới. Khóa Restic sau ngắt cưỡng bức cần quản trị viên đối chiếu theo quy trình CLI; web không tự unlock.

## Giới hạn

Một máy Ubuntu/Linux, một worker và runtime do một tài khoản quản lý. Không chống việc người cùng UID cố tình thay file/DB/khóa giữa các lệnh; tránh sửa cấu hình/symlink khi đang chạy. Fingerprint không đóng băng nội dung filesystem. Giới hạn cây phía adapter có thể khiến snapshot lớn phải duyệt/restore bằng CLI. Audit xoay vòng hữu hạn; thiếu bằng chứng sẽ yêu cầu đối chiếu. Không tải file/ZIP, mở file manager, chọn target tùy ý, cancel, AI, SFTP, config/timer control hoặc retention apply từ web; không tự bật service.

Xem [báo cáo thực tế và file thay đổi](WEB-RESTORE-TEST-RESULTS.md), [duyệt snapshot](screenshots/snapshot-files.png), [mobile](screenshots/snapshot-files-mobile.png), [xác nhận](screenshots/restore-confirmation.png), [kết quả](screenshots/restore-succeeded.png), [Tác vụ](screenshots/restore-jobs.png).
