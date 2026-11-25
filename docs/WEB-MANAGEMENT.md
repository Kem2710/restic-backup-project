# Chính sách, lịch systemd và bảo trì kho từ web — đợt 5

**Cập nhật đợt 6:** schema mới nhất là **6**, chỉ bổ sung lưu trữ AI; hướng dẫn nâng cấp demo/admin hiện có và quyền AI riêng tại [WEB-AI.md](WEB-AI.md). Các phần mô tả schema 3/4/5 bên dưới ghi lại thiết kế từng đợt, không yêu cầu hạ DB hoặc chạy lại khởi tạo.

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

Chính sách backup (sao lưu) vẫn nằm trong JSON của Bash. Retention là chính sách giữ snapshot (bản ghi dữ liệu tại một thời điểm); check kiểm tra kho. Worker là tiến trình riêng xử lý tác vụ bền vững; systemd tiếp tục là bộ lập lịch duy nhất. Đợt 5 thêm trang **Chính sách**, kiểm tra phạm vi unit (đơn vị quản lý của systemd), xem trước/xác nhận thay đổi và tác vụ bảo trì. Không thay nguồn, kho, mật khẩu, thư mục khôi phục hoặc chương trình thực thi từ web.

## Dùng lại demo và quản trị viên hiện có

Các lệnh bên dưới dành cho demo đang dùng của bạn, **chưa được tự chạy trên runtime đó khi phát triển**. Không chạy lại `prepare-web-demo.sh`, `init-db`, `create-admin`, không xóa DB hoặc thu hồi phiên. Dừng web và worker cũ bằng Ctrl+C, đợi worker thoát; nếu tác vụ bị gián đoạn phải đối chiếu theo [WEB-JOBS.md](WEB-JOBS.md).

Trong terminal 1:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
umask 077
db_backup_dir=$(mktemp -d "$HOME/backupctl-web-db-backup.XXXXXX")
web/.venv/bin/python -m app.manage backup-db --output "$db_backup_dir/auth-before-stage5.sqlite3"
```

Chỉ sau khi sao lưu thành công mới chạy:

```bash
web/.venv/bin/python -m app.manage migrate-db
```

`backup-db` dùng cơ chế sao lưu SQLite nhất quán, không ghi đè file đích; không dùng `cp` database đang mở. Bản sao có dữ liệu xác thực, giữ riêng ngoài project/Git. Lệnh migration nâng cấu trúc lên **schema 5** và chạy lại an toàn. Không nâng DB đang dùng tự động khi chạy server.

### Quyền mới, mặc định tắt và độc lập

Mở **đúng file settings ở trên**, bổ sung các trường muốn bật, giữ nguyên tất cả đường dẫn và quyền backup/restore cũ. Đây là đoạn bổ sung, không phải toàn bộ file để thay thế:

```json
{
  "allow_policy_changes": true,
  "allow_schedule_control": true,
  "allow_maintenance_jobs": true,
  "maintenance_timeout_seconds": 7200,
  "management_timeout_seconds": 120,
  "maintenance_result_limit_bytes": 4194304
}
```

| Trường | Mặc định, ý nghĩa |
|---|---|
| `allow_policy_changes` | `false`; sửa ngưỡng quá hạn và bốn giá trị retention |
| `allow_schedule_control` | `false`; xem trước/cài/đổi/bật/tắt lịch **chỉ khi phạm vi được chứng thực** |
| `allow_maintenance_jobs` | `false`; check hai chế độ và retention dry-run (chạy thử không xóa) |
| `maintenance_timeout_seconds` | 7200 giây; 1–86400, cho check và retention preview |
| `management_timeout_seconds` | 120 giây; 1–600, cho đổi chính sách/điều khiển lịch |
| `maintenance_result_limit_bytes` | 4 MiB; 1 KiB–16 MiB, giới hạn lưu danh sách retention |

`allow_backup_jobs` và `allow_restore_jobs` không cấp ba quyền mới. Có thể bật riêng từng quyền; sidebar liệt kê đúng các quyền hiện tại. GET đã xác thực vẫn đọc được chính sách/lịch khi quyền ghi tắt. Khi quyền bật nhưng worker chưa sẵn sàng, nút gửi yêu cầu bị khóa; backend cũng kiểm tra quyền, phiên, CSRF (token chống yêu cầu giả mạo), Origin (nguồn website) và trạng thái thực tế.

Khởi động terminal 1:

```bash
web/.venv/bin/python -m app.manage serve
```

Terminal 2, cùng settings:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
web/.venv/bin/python -m app.manage worker
```

Đăng nhập bằng tài khoản **Vu** và mật khẩu hiện có tại origin trong settings, thường `http://127.0.0.1:8000/login`. Không có mật khẩu mặc định. Khởi động lại cả web và worker sau khi sửa settings; không bật service web/worker hoặc thay lingering (cơ chế duy trì user manager sau đăng xuất).

## Chính sách: xem trước, xác nhận, đọc lại

Trang `/policy` chỉ trả nguồn/kho, đường dẫn cấu hình và năm giá trị được phép. Không trả password file, mật khẩu, biến môi trường, raw settings (toàn bộ thiết lập thô) hoặc cấu hình JSON tùy ý.

- `max_backup_age_hours`: số nguyên 1–1.000.000 giờ, ngưỡng cảnh báo bản sao đầy đủ đúng phạm vi đã cũ.
- `keep_last`, `keep_daily`, `keep_weekly`, `keep_monthly`: số nguyên 0–1.000.000; ít nhất một giá trị lớn hơn 0. Restic kết hợp các quy tắc trong mỗi nhóm máy + nguồn; không cộng bốn số thành số snapshot chắc chắn được giữ.
- Trường ngoài danh sách, số thực, boolean, số âm hoặc tất cả giá trị giữ bằng 0 bị từ chối trước khi ghi.

Sửa form → **Xem trước thay đổi** → xem trước/sau → **Xác nhận gửi yêu cầu**. Khi gõ, tự làm mới được tạm dừng để tránh mất nội dung. API trả 202 sau khi lưu yêu cầu, **chưa phải thay đổi đã áp dụng**. Chỉ khi worker báo hoàn tất với bằng chứng Bash/audit tương ứng mới coi thành công. Sau đó mở Tổng quan, kiểm tra ngưỡng mới và đọc lại chính sách. Đổi chính sách không tự tạo backup, xóa snapshot hoặc đổi lịch.

Đọc lại bằng đúng cấu hình và state từ settings, không in các trường nhạy cảm:

```bash
backup_config=$(web/.venv/bin/python -c 'import json,os; print(json.load(open(os.environ["BACKUPWEB_SETTINGS"]))["backup_config"])')
backup_state=$(web/.venv/bin/python -c 'import json,os; print(json.load(open(os.environ["BACKUPWEB_SETTINGS"]))["backup_state"])')
XDG_STATE_HOME="$(dirname -- "$backup_state")" bash backupctl.sh --config "$backup_config" policy show --json
XDG_STATE_HOME="$(dirname -- "$backup_state")" bash backupctl.sh --config "$backup_config" status --json
```

Lỗi ghi file giữ nguyên cấu hình cũ nhờ ghi tạm rồi thay thế nguyên tử. Nếu thao tác đã ghi nhưng không lưu được audit cuối, không thể coi là chưa áp dụng: worker chuyển sang gián đoạn cần đối chiếu, giữ trước/sau đã thu được và chặn yêu cầu mới. Không tự phục hồi cấu hình dựa trên suy đoán khi bằng chứng cuối bị mất.

### Khóa và phiên bản cấu hình

Fingerprint là dấu vân tay của nội dung cấu hình và định danh đường dẫn. Xem trước và xác nhận giữ fingerprint; worker/Bash kiểm tra lại trong khóa trước thực thi. File thay đổi sau khi xếp hàng khiến job thất bại, không âm thầm áp dụng lên cấu hình mới.

Tác vụ sửa chính sách/điều khiển lịch bị chặn khi còn job web chờ/chạy hoặc gián đoạn chưa đối chiếu. Một giao dịch SQLite ngắn tuần tự hóa thao tác nhận/claim trên cả ba bảng; cùng người + thao tác + UUID `Idempotency-Key` + nội dung chỉ có một yêu cầu, gửi lại không chạy thêm.

Bash dùng khóa cấu hình theo đường dẫn chuẩn hóa dưới `/tmp/backupctl-locks-UID/config-SHA256.lock`: backup/restore/check/retention và các truy vấn kho tương ứng giữ khóa chia sẻ; `configure`/`policy update` lấy khóa độc quyền. Riêng `status` nạp và kiểm tra cấu hình trong khóa, rồi đóng fd trước truy vấn kho dài: báo cáo dùng bản cấu hình nhất quán trong bộ nhớ tại lúc bắt đầu, không giữ quyền chặn ghi suốt truy vấn Tổng quan. Một lần đọc mới sau khi chính sách áp dụng sẽ thấy giá trị mới. Python giữ cùng khóa chia sẻ lúc nhận yêu cầu. Khóa được kế thừa tới tiến trình Restic do worker tạo, không giải phóng sớm khi cha chết. CLI ngoài web tranh khóa cùng cơ chế; không chỉ kiểm tra DB rồi ghi. Không xóa file khóa để vượt bảo vệ. Hai file config khác nhau cùng kho vẫn có khóa kho và Restic như trước.

CLI ngoài web không đọc hàng đợi SQLite. Nếu quản trị viên chạy `configure` sau khi job mới chỉ xếp hàng, cấu hình có thể đổi; fingerprint khiến job đó bị từ chối khi bắt đầu. Chỉ một runtime/database được dùng để quản trị một bộ config; không hỗ trợ phối hợp hàng đợi giữa nhiều DB độc lập. Không thể chống người cùng UID cố ý bỏ qua CLI, sửa trực tiếp file/khóa hoặc thay chương trình khi đang chạy.

## Phạm vi systemd trước mọi điều khiển

Trang `/schedule` vẫn hiển thị kết quả timer/service và thêm phần **Phạm vi & điều khiển lịch**. Kiểm tra tên `backupctl.service` là chưa đủ. Bash đối chiếu:

- File service/timer trong đúng thư mục user unit, đường dẫn thật, nội dung đúng bộ sinh quản trị đợt 5 và dấu kiểm tra file.
- `FragmentPath`, `DropInPaths`, các thư mục drop-in hiện có trong đường tìm unit, kể cả ghi đè chưa reload.
- `ExecStart` **đang có hiệu lực** qua dữ liệu có kiểu của `busctl`, đúng argv (mảng đối số), CLI/config, HOME/XDG/state/cache/Restic; môi trường và file môi trường, các lệnh trước/sau cũng được kiểm tra.
- Timer thực sự kích hoạt đúng service; lịch, Persistent, độ trễ và độ chính xác khớp; trạng thái bật/tắt chỉ hỗ trợ enabled/disabled và active/inactive.

Unit quản trị được sinh với `env -i`, chỉ môi trường được chọn rõ và Bash `--noprofile --norc`; không kế thừa shell/Restic secret của user manager. Lệnh backup từ timer vẫn đi qua Bash, khóa cấu hình/kho/Restic và audit; **không tạo web job**. Xem kết quả của nó ở **Nhật ký CLI/timer**, không suy ra từ hàng đợi web.

| Phạm vi | Hành vi |
|---|---|
| `matched` | Đã xác minh; có thể xem trước đổi giờ và xác nhận bật/tắt nếu quyền/worker cho phép |
| `absent` | Cả hai unit chưa có và không có override; cho preview/xác nhận **cài mới riêng**, chưa tự bật |
| `unverified` | Khác định nghĩa/phạm vi, có override hoặc chưa chứng thực được; từ chối điều khiển |
| `unreachable` | Không có bus/công cụ; từ chối điều khiển, không đoán unit vắng mặt |

Unit cũ tạo bằng CLI, kể cả có vẻ trỏ đúng cấu hình, được xử lý bảo thủ là chưa chứng thực nếu không khớp định dạng/môi trường hiệu lực. Web **không tự nhận quản lý**, không ghi đè hoặc tắt unit đó. Khả năng đọc trạng thái timer không đồng nghĩa có quyền sửa nó.

### Khi unit đang trỏ cấu hình khác

Quản trị viên tự kiểm tra bằng các lệnh **chỉ đọc**:

```bash
systemctl --user cat backupctl.service backupctl.timer
systemctl --user show backupctl.service -p FragmentPath -p DropInPaths -p ExecStart -p EnvironmentFiles
systemctl --user show backupctl.timer -p FragmentPath -p DropInPaths -p Unit -p Triggers -p TimersCalendar
```

Đọc kết quả tại máy chủ, không công khai log có môi trường nhạy cảm. Nếu unit phục vụ cấu hình khác, giữ nguyên và quản trị lịch đó bằng quy trình của chủ cấu hình; web demo chỉ đọc. Nếu chủ máy muốn thay phạm vi, phải chủ động sao lưu unit/drop-in, xác định tác vụ đang chạy, dừng và di chuyển đúng unit cũ theo quy trình quản trị riêng. Đợt này không cung cấp nút chiếm quyền hoặc lệnh tự động xóa unit cũ. Không chạy `schedule install` chỉ để vượt cảnh báo web.

### Chọn lịch và xử lý lỗi

Chỉ nhập giờ/phút hằng ngày; không nhận calendar tùy ý, unit name, config path hoặc executable từ client. Preview dùng `systemd-analyze calendar` thật để kiểm tra cú pháp và lần chạy dự kiến, hiển thị múi giờ máy chủ (`date`, không phải múi giờ trình duyệt). Lần chạy dự kiến chưa gồm độ trễ ngẫu nhiên và thời gian chờ tài nguyên.

Cài/đổi lịch cần modal (hộp thoại) xác nhận lịch cũ/mới, cấu hình và múi giờ. Bật/tắt có xác nhận riêng. Worker kiểm tra lại fingerprint config và unit bên trong khóa lịch chung toàn UID trước khi thao tác. Giữ **Persistent=true**, độ trễ ngẫu nhiên tối đa **300 giây**, độ chính xác **60 giây**. Persistent có thể chạy bù khi bật/restart timer. Tắt timer không hủy service đã bắt đầu; không tự bật lingering hoặc đánh thức máy.

Cài/đổi nhiều bước có bản sao unit trước thay đổi tại `backup_state/unit-recovery-JOB_ID`, file riêng tư. Lỗi thay file/nạp lại/khởi động khiến Bash thử phục hồi file và trạng thái cũ rồi truy vấn lại. Chỉ báo hoàn tác hoàn tất khi kiểm chứng được; hoàn tác chưa chứng thực hoặc timeout/crash trở thành **gián đoạn cần đối chiếu**, không báo thành công hoặc tự thử lại. Thư mục bằng chứng được giữ cho quản trị viên. Đổi lịch không tự cập nhật mốc backup đầy đủ; chỉ một backup thực sự có bằng chứng đúng phạm vi mới cập nhật mốc đó.

## Check và retention qua worker chung

Trang Chính sách có ba lựa chọn, đều cần xác nhận:

1. **Kiểm tra cấu trúc**: Bash gọi `check --json`.
2. **Đọc toàn bộ dữ liệu**: Bash gọi `check --json --read-data`, có thể mất nhiều thời gian.
3. **Xem trước retention**: Bash gọi `forget --dry-run --json --group-by host,paths` với đúng bốn giá trị trong JSON hiện hành. Không có API/nút `--apply`, prune, xóa snapshot hoặc unlock.

Không chạy trong request HTTP và không dùng timeout đọc 30 giây. Tác vụ dùng timeout bảo trì riêng, cùng khóa/heartbeat (nhịp báo còn sống)/nhận dạng tiến trình và xử lý gián đoạn như backup/restore. Mã 0 vẫn cần kết quả của chính subprocess cùng audit đúng action/correlation/digest; không lấy sự kiện hoặc snapshot gần nhất của tác vụ khác làm bằng chứng. Check không được gọi là backup thành công và không làm mới mốc backup đầy đủ.

Kết quả retention đã hoàn tất có liên kết **Xem kết quả retention**, hiển thị:

- Nhãn **Chỉ xem trước, chưa xóa dữ liệu**, chính sách, lúc nhận/hoàn tất, fingerprint.
- Từng ID snapshot đầy đủ có sao chép, thời điểm, máy và nguồn; quyết định dự kiến giữ/xóa do **Restic** trả về, không có thuật toán Python thay thế.
- Phân trang 25 hàng ở UI, API 1–200 hàng, offset tối đa 100.000, trên tập kết quả đã lưu có giới hạn.

Worker đọc hết đầu ra, chỉ lưu dữ liệu cho phép trong hạn mức và kiểm tra tổng số/hash khớp summary của Bash/audit. Vượt giới hạn hoặc thiếu bản ghi thì job thất bại, không công bố tập quyết định bị cắt. Không lưu raw stdout/stderr. Không ước tính dung lượng chắc chắn thu hồi. Sau thay đổi kho/chính sách, preview cũ chỉ còn là bằng chứng lịch sử; tạo preview mới khi cần, không hứa tập xóa cũ còn đúng.

## API, audit và cấu trúc dữ liệu

Tất cả API cần quản trị viên. Mọi POST cần CSRF/Origin, JSON chặt chẽ. POST tạo job còn cần header UUID `Idempotency-Key`; preview không tạo job hoặc ghi file.

| API | Nội dung |
|---|---|
| `GET /api/policy` | Cấu hình đã lọc, fingerprint và quyền |
| `POST /api/policy/preview` | Năm số nguyên + `confirmation_fingerprint`; trả trước/sau |
| `POST /api/policy` | Cùng body, trả 202 job `policy_update` |
| `GET /api/schedule/scope` | Phạm vi unit và định danh dự kiến đã lọc |
| `POST /api/schedule/preview` | `hour`, `minute`, `confirmation_fingerprint` |
| `POST /api/schedule/actions` | `action`: install/update/enable/disable; `unit_fingerprint`, `confirmation_fingerprint`; chỉ install/update có hour/minute |
| `POST /api/jobs/check` | `mode`: metadata/read_data; `confirmation_fingerprint`; trả 202 |
| `POST /api/jobs/retention-preview` | `confirmation_fingerprint`; trả 202 |
| `GET /api/jobs/{id}/retention-preview` | Kết quả đã hoàn tất, phân trang `limit`, `offset` |

API jobs cũ vẫn tương thích, bổ sung operation và trường `parameters`, `before`, `after`, summary bảo trì. `GET /api/jobs` liệt kê chung, chỉ tải danh sách retention khi mở liên kết riêng. HTTP 403 là quyền/CSRF, 409 là phiên bản/phạm vi/job xung đột, 422 là tham số sai, 503 là worker/migration/cấu hình chưa sẵn sàng. Lỗi đọc không chuyển thành thành công hoặc dữ liệu mặc định.

Schema 5 **thêm `management_jobs` và chỉ mục**, giữ nguyên `backup_jobs`, `restore_jobs`, admin, phiên, giới hạn đăng nhập và worker. Không sửa `sqlite_master`, drop/recreate bảng hay sao chép JSON cấu hình backup vào DB. Bảng mới cần thiết vì CHECK cũ chỉ nhận đúng backup hoặc restore. Ba bảng dùng **một hàng đợi logic**, một worker chọn job cũ nhất dưới cùng khóa giao dịch. Chỉ lưu tham số được phép, định danh/fingerprint, người yêu cầu, thời gian, trạng thái, trước/sau, mã CLI và mã tương quan; không lưu secret/session hoặc raw settings.

Job `queued` chứng minh **đã nhận**; `succeeded` cùng bằng chứng Bash/audit chứng minh **đã áp dụng/hoàn tất**. Audit CLI vẫn có start/end, scope và correlation; dữ liệu trước/sau cho phép nằm trong `detail`. Không coi policy/check/retention/lịch là backup đầy đủ. Job gián đoạn cần dừng worker, đối chiếu kho/config/unit/audit trước `review-job`, theo [quy trình cũ](WEB-JOBS.md).

## Kiểm tra thủ công và hoàn nguyên sau trình diễn

1. Ghi lại năm số chính sách, lịch/trạng thái và fingerprint trước demo; chỉ chọn demo có quyền quản trị phù hợp.
2. Đổi ngưỡng, kiểm tra chi tiết job đã áp dụng, làm mới Tổng quan và đọc lại CLI bằng cấu hình của demo. Chạy check hai chế độ, so snapshot count và mốc backup đầy đủ trước/sau.
3. Chạy retention preview, đọc nhóm và danh sách, đối chiếu snapshot count không giảm. Không gọi retention apply.
4. Chỉ thử lịch nếu đã xác minh đúng phạm vi và chủ máy chủ động cho phép. Đợt phát triển này dùng mock (bộ mô phỏng) riêng; không yêu cầu thay timer thật để nghiệm thu tự động.
5. Để hoàn nguyên chính sách, nhập đúng năm số ban đầu qua Chính sách, preview và xác nhận mới với fingerprint mới. Hoặc khi không còn tác vụ, dùng CLI `configure` với đúng config và số cũ. Không phục hồi cả JSON cũ nếu có thay đổi khác cần giữ.
6. Với unit đã quản lý đúng phạm vi, đổi lại giờ gốc, rồi bật/tắt về trạng thái ban đầu bằng xác nhận mới. Nếu cần trạng thái enabled nhưng inactive, đối chiếu bằng CLI tại máy chủ; UI bật dùng `--now`, không giả là phục hồi được mọi tổ hợp.
7. Nếu hoàn tác lỗi/gián đoạn: dùng đường dẫn `unit-recovery-JOB_ID` của đúng job, đọc audit và so sánh file/trạng thái thực tế trước khi quản trị thủ công. Không chép đè nếu unit đã chuyển phạm vi sau đó. Thao tác sao lưu/khôi phục DB chỉ thực hiện khi web/worker dừng, giữ bản sao và quyền 600; không hạ code schema 4 lên DB schema 5 một cách tùy ý.
8. Đóng web/worker bằng Ctrl+C; có thể đặt lại ba quyền mới thành false và khởi động lại cả hai. Giữ tài khoản, DB và dữ liệu demo cũ.

## Bằng chứng và giới hạn

Xem [nghiệm thu đợt 5](WEB-MANAGEMENT-TEST-RESULTS.md), [hồi quy restore và hash](WEB-RESTORE-TEST-RESULTS.md), [systemd](SYSTEMD.md). Kiểm thử Chrome/HTTP/Restic thật dùng runtime `/tmp`, systemd control dùng mô phỏng có trạng thái và kiểm tra calendar/unit offline bằng công cụ thật. **Mock không chứng minh timer thật đã kích hoạt backup.** Không tự nâng DB, sửa settings hoặc cài/bật/tắt timer demo đang dùng. Chưa triển khai AI, SFTP/cloud, scheduler Python, retention apply/unlock từ web hoặc cài service web/worker.
