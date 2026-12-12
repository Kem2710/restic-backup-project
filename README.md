# Hệ thống sao lưu và khôi phục tự động trên Ubuntu với Restic

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

Bản mã nguồn trên GitHub chỉ chứa code, test, tài liệu và cấu hình mẫu; dữ liệu vận hành và bằng chứng chẩn đoán đầy đủ giữ tại máy. Xem [phạm vi công bố và kiểm tra an toàn](docs/GITHUB-PUBLISHING.md). Nghiệm thu Gemini thật thành công vẫn đang chờ.

Đồ án môn **Linux và phần mềm nguồn mở**, triển khai giao diện dòng lệnh (CLI) bằng Bash trên một máy Ubuntu. Ứng dụng điều phối Restic CLI cài riêng, không sao chép hoặc nhận mã nguồn Restic là phần nhóm tự viết. Kho sao lưu hiện chỉ đặt trên hệ thống tập tin cục bộ, có thể trên ổ ngoài đã được gắn vào hệ thống (mount).

Snapshot là bản ghi dữ liệu tại một thời điểm; một snapshot tồn tại chưa chứng minh việc đọc nguồn đã đầy đủ. Backup là thao tác sao lưu, restore là khôi phục. Retention là chính sách giữ lại snapshot; audit log là nhật ký phục vụ đối chiếu tác vụ. Các tên lệnh này được giữ nguyên khi sử dụng.

## 1. Bắt đầu

Nếu máy đã có công cụ, chỉ cần `doctor`, demo và kiểm thử. Chỉ chạy trình cài đặt khi chính bạn muốn cài dependency (công cụ phụ thuộc); trình này gọi sudo. Không chạy toàn bộ ứng dụng bằng root.

```bash
bash scripts/install-deps.sh
bash backupctl.sh doctor
bash scripts/demo.sh
bash scripts/verify.sh
```

Demo và kiểm thử chỉ dùng dữ liệu giả trong thư mục mới dưới `/tmp`, không cài/bật timer. Demo giữ lại kết quả và tạo `DEMO-REPORT.md` tiếng Việt ở thư mục tạm. `/tmp` có thể bị dọn sau khởi động, không phải nơi lưu bản sao lâu dài.

Tài liệu: [bắt đầu nhanh bằng tiếng Việt](docs/QUICKSTART.vi.md), [kịch bản trình bày khoảng 10 phút](docs/DEMO.vi.md), [kết quả kiểm thử](docs/TEST-RESULTS.md), [systemd](docs/SYSTEMD.md), [nguồn tham khảo](docs/REFERENCES.md).

Để chuẩn bị môi trường và chạy web/worker bằng các script `setup.sh`, `start.sh`, `stop.sh`, xem [hướng dẫn chạy cục bộ](docs/LOCAL-SCRIPTS.md).

## 2. Chức năng

- Kiểm tra môi trường; tạo, xem và cập nhật cấu hình JSON an toàn, không thực thi cấu hình.
- Khởi tạo kho chủ động; mật khẩu nhập kín, có xác nhận, lưu trong file riêng quyền 600/400 ngoài Git và nguồn.
- Sao lưu nhiều nguồn có dấu cách, áp dụng loại trừ; xem snapshot và file; khôi phục toàn bộ hoặc chọn đúng file/thư mục vào đích mới/trống.
- Khóa ứng dụng bằng flock, giữ nguyên khóa riêng của Restic; kiểm tra điểm mount trước truy cập kho; không tự init/unlock.
- Retention mặc định chỉ xem trước; `--apply` mới forget/prune thật, tách khỏi backup và timer.
- Kiểm tra toàn vẹn, thống kê dữ liệu logic và dung lượng cấp phát trên ổ; log có xoay vòng.
- Xem trạng thái tổng hợp `status`, đánh giá độ mới bằng bằng chứng đúng phạm vi, cảnh báo quá hạn mặc định 48 giờ.
- Quản lý service (đơn vị chạy tác vụ) và timer (đơn vị đặt lịch) của systemd người dùng; phân biệt lỗi truy vấn với trạng thái inactive thông thường.
- Menu gọi lại CLI; JSON dành cho tích hợp giao diện sau này.
- Backend trong `web/`: FastAPI, một quản trị viên/phiên SQLite, CSRF/Origin; dashboard Jinja2/Bootstrap/JavaScript thuần. Đợt 3–5 có hàng đợi SQLite và worker chung gọi Bash backup/restore/check, duyệt file snapshot, sửa chính sách, lịch có xác minh phạm vi và xem trước retention; mặc định chỉ xem, bật ghi có chủ đích. Xem [hướng dẫn web](web/README.md), [nâng cấp và chạy backup/restore](docs/WEB-RESTORE.md), [nghiệm thu đợt 3](docs/WEB-JOBS-TEST-RESULTS.md).

AI hỗ trợ phân tích sự cố (đợt 6) dùng Gemini qua SDK chính thức, luôn xem trước/xác nhận và mặc định tắt. Chỉ gửi bằng chứng có cấu trúc đã lọc, không gửi log thô hoặc secret, không tự chạy lệnh. [Hướng dẫn nâng cấp/key/model](docs/WEB-AI.md), [nghiệm thu](docs/WEB-AI-TEST-RESULTS.md).

Bản vá Gemini hiện tách schema sinh JSON gọn khỏi hợp đồng kiểm tra backend nghiêm ngặt để xử lý lỗi schema_complexity: [thay đổi, kiểm thử và lệnh nghiệm thu thật một lần](docs/WEB-AI-PROVIDER-SCHEMA.md). Mock chưa chứng minh Google đã chấp nhận schema mới.

Đợt 7 bổ sung bộ triển khai **systemd user cho web và worker riêng**, có xem trước, kiểm tra va chạm, sao lưu unit, cài/gỡ/hoàn nguyên; không tự start/enable. Trên máy demo đã đối chiếu vận hành thật sau reboot/đăng nhập, backup/restore SHA-256, check metadata, retention preview và hai lần timer backup; trạng thái cuối **02:00, disabled/inactive, scope matched**. Với demo/database/admin đã có, xem [triển khai và vận hành](docs/DEPLOYMENT-SYSTEMD-USER.md), [checklist demo](docs/OPERATIONS-ACCEPTANCE.md), [timer và hoàn nguyên](docs/TIMER-ACCEPTANCE.md), [bằng chứng nghiệm thu Đợt 7](docs/STAGE7-TEST-RESULTS.md). **Nghiệm thu AI thật thành công còn chờ**; không cần gọi Gemini để demo backup/restore/check.

## 3. Cấu trúc và phần tự phát triển

```text
backupctl.sh             điểm vào thống nhất; --config đặt trước lệnh
lib/cli.sh               phân tích tham số, trợ giúp và menu
lib/config.sh            kiểm tra JSON, đường dẫn và cập nhật nguyên tử
lib/common.sh            dependency, audit, xoay log, khóa, gọi Restic
lib/operations.sh        init, backup, snapshot, restore, retention, stats
lib/schedule.sh          lịch, sinh unit và truy vấn/control systemd
lib/status.sh            thu thập thông tin kho, nguồn và bằng chứng audit
lib/status.jq            tổng hợp bằng chứng và cảnh báo bằng jq
config/                 cấu hình mẫu và mẫu loại trừ
systemd/                mẫu service/timer
scripts/                cài dependency, kiểm tra, demo và nghiệm thu
tests/                  tích hợp Restic thật và mô phỏng systemd
docs/                   vận hành, thuyết trình, kiểm thử, tham khảo
web/                    backend, dashboard, auth, migration và worker backup/restore/bảo trì
```

Nhóm phát triển việc điều phối, kiểm tra cấu hình/đường dẫn, CLI/menu, khóa, audit, đánh giá status, cảnh báo, lịch, demo, kiểm thử và tài liệu. Restic cung cấp mã hóa, chia khối, chống lưu trùng (deduplication), nén, snapshot, restore, check và thuật toán forget/prune. jq xử lý JSON; flock khóa tiến trình; systemd thực thi lịch. Giấy phép và quyền tác giả của các thành phần bên ngoài giữ nguyên; không sửa tài liệu hoặc giấy phép bên thứ ba.

JSON là định dạng dữ liệu có cấu trúc. JSON Lines là mỗi dòng một đối tượng JSON, dùng cho backup, ls, restore, check và audit. `status --json`, `schedule status --json`, snapshots và stats xuất một tài liệu JSON; thông báo chẩn đoán đi qua stderr (luồng lỗi), dữ liệu đi qua stdout (luồng đầu ra).

## 4. Môi trường và cài đặt

Ubuntu, Bash >=4, Restic >=0.16.0, jq >=1.6, GNU coreutils, findutils, util-linux, sed, grep. systemd/systemd-analyze cần cho lịch và kiểm tra unit; ShellCheck phân tích tĩnh mã Bash. Lõi CLI không cần Python hoặc framework; backend tùy chọn trong `web/` dùng Python và venv riêng theo [hướng dẫn backend](web/README.md). Phiên bản thực tế đã chạy được ghi trong [bảng kiểm thử](docs/TEST-RESULTS.md); tương thích phiên bản Restic khác chưa được kiểm chứng bằng đầy đủ ma trận chạy.

```bash
bash scripts/install-deps.sh  # apt update/install, explicit sudo only here
bash scripts/check-deps.sh
```

`doctor` in phiên bản, công cụ thiếu và khả năng truy cập user manager (trình quản lý service của tài khoản). Nguồn phải đọc/tìm kiếm được; không cần quyền ghi nguồn. Kho và đích khôi phục cần quyền ghi. Nếu thiếu công cụ, CLI báo cách cài; không tự cài.

## 5. Cấu hình

Mặc định: `${XDG_CONFIG_HOME:-$HOME/.config}/backupctl/config.json`; password mặc định là file `password` cùng thư mục. Mẫu đầy đủ ở `config/example.json`; cần thay placeholder (giá trị mẫu chờ điền). Các đường dẫn cấu hình phải tuyệt đối, đặt trong dấu nháy nếu có khoảng trắng.

```bash
mkdir -p "$HOME/backupctl-data" "$HOME/backupctl-sample-config"
printf 'example data\n' > "$HOME/backupctl-data/report.txt"
printf 'setting=yes\n' > "$HOME/backupctl-sample-config/app.conf"
bash backupctl.sh configure \
  --source "$HOME/backupctl-data" \
  --source "$HOME/backupctl-sample-config" \
  --repository "$HOME/backupctl-storage/repository" \
  --password-file "$HOME/.config/backupctl/password" \
  --restore-dir "$HOME/backupctl-restores" \
  --exclude-file "$PWD/config/excludes.txt"
bash backupctl.sh config show --json
bash backupctl.sh config validate
bash backupctl.sh configure --keep-last 10 --keep-daily 14
```

Cập nhật giữ trường không chỉ định. Nếu có `--source`, truyền lại toàn bộ danh sách nguồn. Có thể nhập JSON hoàn chỉnh bằng `configure --from /absolute/example.json`, sau đó ghi đè từng trường bằng cờ. `--exclude-file none` và `--mountpoint none` xóa lựa chọn tương ứng.

```bash
bash backupctl.sh configure --max-backup-age-hours 48
bash backupctl.sh status
bash backupctl.sh status --json
```

`max_backup_age_hours` là số nguyên dương 1..1000000. Cấu hình cũ thiếu trường này được đọc với mặc định 48 giờ, không tự ghi lại file. Schema (quy tắc kiểm tra cấu trúc dữ liệu) chặn trường lạ, JSON sai, retention toàn số 0 và số không hợp lệ. Chỉ sau khi kiểm tra, file tạm quyền 600 cạnh cấu hình được thay thế nguyên tử, tránh file dở dang.

Đường dẫn được chuẩn hóa bằng `realpath -m`, có xét liên kết tượng trưng đang tồn tại. Nguồn không được chồng lấn kho, mật khẩu, cấu hình, state (thư mục trạng thái/cache/log) hoặc nơi restore; các nguồn không được bao nhau. Hãy chọn thư mục dữ liệu cụ thể thay vì cả `$HOME` nếu metadata (dữ liệu quản trị) cũng nằm trong đó.

Với ổ ngoài đã mount, dùng đúng điểm mount gốc:

```bash
bash backupctl.sh configure \
  --repository "/media/$USER/BackupDisk/restic-repo" \
  --mountpoint "/media/$USER/BackupDisk"
```

Kiểm tra này xác nhận có mount, chưa kiểm tra UUID (định danh ổ). Không thay liên kết/mount đồng thời với tác vụ; thay đổi filesystem có chủ đích giữa lúc kiểm tra và sử dụng nằm ngoài mô hình an toàn một người dùng.

## 6. Khởi tạo và sao lưu

```bash
bash backupctl.sh init        # hidden password + confirmation, only if file absent
bash backupctl.sh backup
bash backupctl.sh backup --json
bash backupctl.sh snapshots
bash backupctl.sh snapshots --json
bash backupctl.sh ls --snapshot latest
```

Password phải ở ngoài project, mọi cây làm việc Git và mọi nguồn, là file thường không rỗng thuộc người dùng hiện tại, quyền 600/400, không có liên kết cứng. `init` tạo file qua nhập kín có xác nhận nếu chưa có; không truyền mật khẩu thật qua đối số hoặc audit. Giữ một bản mật khẩu ở nơi an toàn riêng. Khởi tạo lặp lại xác thực và giữ nguyên kho; thư mục không rỗng chưa phải kho bị từ chối.

Backup không tự init/unlock khi lỗi. Restic trả 0 là hoàn tất đầy đủ, 3 là không đầy đủ; mọi mã khác 0/không biết đều được giữ là lỗi. Tóm tắt JSON được lưu tạm riêng để ghi ID snapshot vào audit; kết quả hiện sau khi hoàn tất, chưa có tiến độ trực tiếp. Các biến môi trường `RESTIC_*` bị loại trước lời gọi, rồi đặt rõ kho, password file và cache. Có thể chọn executable riêng bằng `BACKUPCTL_RESTIC=/absolute/restic`.

Các tác vụ kho được tuần tự hóa bằng flock theo người dùng và đường dẫn kho chuẩn hóa dưới `/tmp/backupctl-locks-UID`. Không xóa file khóa để tránh đổi inode (định danh file đang được khóa). Khóa Restic vẫn hoạt động. Lời gọi Restic trực tiếp, tài khoản khác hoặc alias qua bind mount vẫn cần dựa vào khóa của Restic.

## 7. Khôi phục an toàn

```bash
bash backupctl.sh ls --snapshot latest --json
bash backupctl.sh restore --snapshot latest
bash backupctl.sh restore --snapshot latest --target "$HOME/recovery-review-1"
# Replace the example ID and path with actual values from snapshots and ls:
bash backupctl.sh restore --snapshot 0123abcd \
  --target "$HOME/recovery-single-1" \
  --path "/home/YOUR_USER/backupctl-data/report.txt"
```

Không có `--target`, CLI tạo đích mới có thời gian và số ngẫu nhiên dưới `restore_dir`. Đích chỉ được mới/trống, kể cả file ẩn; không chồng nguồn hiện tại, nguồn gốc của snapshot cũ, kho, metadata hoặc thư mục hệ thống nhạy cảm. Nguồn đã mất vẫn có thể restore. ID/prefix 8–64 chữ số thập lục phân phải xác định duy nhất; `latest` là snapshot mới nhất **toàn kho**, được cố định thành ID đầy đủ trước restore.

`--path` là đường dẫn chính xác trong snapshot; ký tự mẫu trong tên file được escape (vô hiệu hóa ý nghĩa ký tự đại diện). Không có node (mục file/thư mục) thì lỗi trước khi tạo đích. Mọi restore dùng `--verify`. Nguồn `/home/alice/data/report.txt` khôi phục vào `/tmp/recovery` sẽ tạo `/tmp/recovery/home/alice/data/report.txt`; chọn một file vẫn giữ cấu trúc này. Xem và đối chiếu trước khi tự chép lại vào nguồn; CLI không cung cấp ghi đè trực tiếp nguồn.

## 8. Status và cảnh báo quá hạn

Status đọc các phần còn sẵn sàng ngay cả khi nguồn mất, kho chưa init, chưa có snapshot hoặc thiếu systemd; không backup/init/unlock, sửa cấu hình, ghi audit, bật timer hay chạy kiểm tra dữ liệu chuyên sâu. Restic có thể tạo cache/khóa đọc bình thường. Cấu hình sai không thể diễn giải hoặc thiếu jq vẫn là lỗi đầu vào trước khi lập báo cáo.

Mỗi audit mới có `schema_version:2`, `run_id`, `scope` gồm đường dẫn config/kho, hostname (tên máy), tập nguồn đã sắp xếp; `snapshot_id` riêng khi backup có tóm tắt. Không chứa mật khẩu. Status đọc log hiện tại và `.1`..`.3`, chỉ dùng sự kiện backup kết thúc đúng phạm vi. Hoàn tất đầy đủ cần `result=success`, `exit_code=0` **và snapshot ID còn tồn tại, khớp host và đúng tập nguồn hiện tại**. Đổi thứ tự nguồn không đổi phạm vi; đổi nguồn/host/config/kho thì đổi phạm vi.

| Giá trị | Diễn giải |
|---|---|
| `fresh` | Có bằng chứng đầy đủ; tuổi tính từ thời điểm kết thúc không vượt ngưỡng |
| `overdue` | Có bằng chứng đầy đủ nhưng tuổi lớn hơn ngưỡng |
| `never-backed-up` | Chưa có bản sao/bằng chứng đúng phạm vi trong kho truy cập được, hoặc kho mới chưa init |
| `unknown` | Không đủ bằng chứng hoặc thời gian bất thường; không suy đoán thành công |

`last_backup` tách khỏi `last_full_backup`: lần gần nhất có thể `incomplete`/failed trong khi vẫn có bản đầy đủ cũ. Exit 3 không cập nhật mốc thành công đầy đủ. Snapshot của host/nguồn khác, snapshot do Restic ngoài ứng dụng tạo, log cũ không có scope, log bị xoay mất hoặc ID đã bị xóa không đủ để kết luận đầy đủ. Timestamp (mốc thời gian) sai/tương lai gây cảnh báo và không được mặc định fresh. Audit là bằng chứng vận hành tin cậy trong tài khoản, không phải chứng thư mật mã chống người dùng sửa log.

Timer/service là unit chung của người dùng, có thể đang trỏ tới cấu hình khác. Status ghi rõ phạm vi timer chưa được xác minh và không dùng `Result=success` của service làm bằng chứng backup cho cấu hình hiện tại. Đối chiếu `systemctl --user cat backupctl.service` khi cần.

Status trả **0** nếu báo cáo được lập và chỉ có cảnh báo vận hành (quá hạn, incomplete, nguồn mất, kho chưa init, thiếu systemctl, unit chưa cài/disabled/failed). Lỗi truy vấn thật như Restic không mở được kho tồn tại, không truy cập user bus hoặc lỗi đọc audit trả **70**, vẫn xuất JSON các phần đã thu thập; chi tiết mã Restic nằm ở `repository.exit_code`. `schedule status` trả 0 nếu truy vấn được, kể cả service thất bại; thiếu systemctl trả 69, lỗi kết nối/truy vấn trả 70. Vì vậy hãy đọc trường trạng thái, không chỉ mã thoát.

## 9. Retention, kiểm tra và dung lượng

```bash
bash backupctl.sh retention              # preview
bash backupctl.sh retention --dry-run --json
bash backupctl.sh retention --apply      # explicitly forget and prune
bash backupctl.sh check                  # structure/metadata
bash backupctl.sh check --read-data      # read/verify all stored data; may be slow
bash backupctl.sh stats
bash backupctl.sh stats --mode raw-data --json
```

Retention nhóm **mọi snapshot toàn kho theo `host,paths`**, áp dụng luật riêng cho từng nhóm. Đổi tên máy hoặc bộ nguồn tạo nhóm khác; `keep-last 1` có thể giữ hơn một snapshot toàn kho. Daily/weekly/monthly giữ bản mới nhất theo kỳ lịch có snapshot; các luật kết hợp theo hợp (thỏa bất kỳ luật nào thì được giữ), một snapshot có thể thỏa nhiều luật. Không tính kỳ không có backup. Đọc danh sách dry-run (chỉ xem trước) trước khi dùng `--apply`. Forget xóa tham chiếu snapshot; prune dọn dữ liệu không còn được tham chiếu, có thể lâu và cần khóa độc quyền. Backup/timer không tự dọn.

Stats ghi đơn vị byte. `restore-size` là dữ liệu logic qua các snapshot và có thể đếm các phiên bản lặp; `raw-data` là thống kê blob (khối dữ liệu lưu) của Restic. `repository_allocated_bytes` lấy từ `du -s -B1`, là block filesystem cấp phát gồm metadata; không phải dữ liệu logic, dung lượng chắc chắn thu hồi hoặc dung lượng ổ còn trống. Nén/reflink (chia sẻ khối trên filesystem) có thể làm số liệu khác nhau.

## 10. Lịch, log và menu

```bash
bash backupctl.sh schedule install
bash backupctl.sh schedule set-calendar --calendar '*-*-* 03:30:00'
bash backupctl.sh schedule enable
bash backupctl.sh schedule status
bash backupctl.sh schedule disable
bash backupctl.sh logs --lines 30
bash backupctl.sh logs --json
bash backupctl.sh menu
```

`install` chỉ tạo unit và reload manager, không bật timer. Mặc định **02:00 hằng ngày**, trễ ngẫu nhiên tối đa 5 phút, độ chính xác 1 phút. Lịch và unit được kiểm tra trước thay thế. `schedule status --json` dùng thuộc tính từ `systemctl show`, tách user manager không truy cập được, unit chưa cài, timer disabled/inactive/waiting và service chưa có thông tin lần chạy/đang chạy/đã thành công/thất bại. Service oneshot chạy một lần rồi inactive là bình thường. Timestamp 0/rỗng được in là chưa có, không biến thành ngày 1970.

Xem [systemd và điều kiện logout/boot](docs/SYSTEMD.md). Máy tắt không chạy tác vụ; `Persistent=true` có thể chạy bù một lần khi timer/user manager trở lại. Demo timer thật có hướng dẫn riêng để lưu và khôi phục lịch, trạng thái enable/disable ban đầu.

Audit tại `${XDG_STATE_HOME:-$HOME/.local/state}/backupctl/events.jsonl`: bắt đầu/kết thúc, tác vụ, kết quả, mã lỗi gốc, thời lượng, phạm vi và ID snapshot. Xoay ở khoảng 1 MiB, giữ `.1`, `.2`, `.3`, khoảng 4 MiB cộng phần vượt của một sự kiện. Không ghi mật khẩu/đối số tùy ý. Chẩn đoán Restic ở stderr; khi chạy service, journal (nhật ký systemd) cũng ghi stdout/stderr. Không ghi được audit bắt đầu thì từ chối tác vụ; lỗi audit kết thúc không biến lỗi backup thành thành công. Help/doctor/status/xem log không ghi audit; `schedule status` không cần cấu hình backup.

Menu có mục 13 xem status và mục 14 đổi ngưỡng giờ; đều gọi lại CLI, không lặp logic.

## 11. Kiểm thử và demo

```bash
bash scripts/verify.sh
bash scripts/demo.sh
```

Bộ cũ dùng Restic thật và kho tạm, bộ bổ sung kiểm tra bằng chứng status, log cũ/xoay vòng, timestamp, sai phạm vi và phục hồi khi mất nguồn. Trạng thái systemd được mô phỏng bằng executable chỉ dùng trong test; không gọi bật/tắt manager thật. Demo kiểm tra cả hai manifest phiên bản, sự có/mất file xóa nhầm, restore chọn thư mục, fresh/overdue qua fixture (dữ liệu giả lập) riêng và tạo báo cáo có hash kỳ vọng/khôi phục. Nếu một bước lỗi, báo cáo FAIL và giữ mã lỗi. Không đưa báo cáo runtime (sinh lúc chạy) hoặc dữ liệu riêng vào Git.

Các kết quả chạy mới nhất, bằng chứng timer do người dùng cung cấp và phần chưa kiểm thử được tách riêng trong [TEST-RESULTS.md](docs/TEST-RESULTS.md). Từng lệnh demo thủ công nằm trong [DEMO.vi.md](docs/DEMO.vi.md).

## 12. Mã lỗi và xử lý

| Mã | Ý nghĩa/hành động |
|---|---|
| 0 | Tác vụ thành công; riêng status vẫn có thể có cảnh báo trong dữ liệu |
| 1, 2 và mã Restic khác | Lỗi Restic; xem stderr, quyền và dung lượng |
| 3 | Backup không đầy đủ; sửa file/quyền rồi thử lại |
| 10 | Kho thiếu (Restic 0.17+); kiểm tra ổ/đường dẫn, chỉ init chủ động kho mới |
| 11 | Khóa Restic (0.17+); chờ và kiểm tra tiến trình, không tự unlock |
| 12 | Sai password (0.17.1+); tìm file đúng |
| 64 / 65 | Tham số sai / cấu hình, đường dẫn không hợp lệ hoặc không an toàn |
| 69 | Thiếu công cụ/điều kiện môi trường |
| 70 | Lỗi truy vấn status; đọc JSON từng thành phần |
| 73 / 75 | Ghi file/audit lỗi / ứng dụng khác giữ khóa kho |
| 130 / 143 | Bị ngắt/kết thúc bằng tín hiệu |

Restic cũ có thể dùng mã lỗi chung; wrapper giữ nguyên mã thật, kể cả mã mới chưa biết. Khi mất điện hoặc bị kill cưỡng bức có thể chỉ có sự kiện start; xem journal và `check`. Không xóa khóa chỉ vì thao tác có vẻ lâu.

## 13. Giới hạn

Một máy Ubuntu, CLI/menu và kho local. Backend web có các trang theo dõi, Chính sách, Tác vụ, phân tích AI và đăng nhập; backup qua hàng đợi/worker chỉ hoạt động khi chủ động bật setting. Đã có duyệt snapshot và restore toàn bộ/chọn mục vào đích mới; đợt 5 thêm chính sách, lịch có xác minh phạm vi và bảo trì; đợt 6 thêm AI hỗ trợ có xác nhận; chưa có retention apply hoặc AI tự vận hành qua web. Chưa có SFTP, cloud, email, Docker hoặc tích hợp tự động sao lưu database của ứng dụng nguồn. SQLite giữ tài khoản/phiên và yêu cầu tác vụ, không thay JSON cấu hình backup. Bản sao cùng ổ không bảo vệ khi ổ hỏng. Mất mật khẩu Restic thì không thể giải mã; cần giữ riêng an toàn. File đang đổi không đảm bảo trạng thái nhất quán của ứng dụng; hãy dừng/quiesce (tạm ngừng ghi) hoặc xuất dữ liệu trước. Không sao chép thô file database đang chạy; cần backup/export nhất quán. SQLite xác thực web có tiện ích `backup-db` riêng theo hướng dẫn vận hành. Check không thay thế diễn tập restore hoặc bản sao độc lập. Status không xác minh nội dung toàn bộ kho; cần check/restore định kỳ.

Nghiệm thu Đợt 7 đã xác minh systemd sau reboot/đăng nhập với `Linger=no`; chưa kiểm chứng chạy khi chưa đăng nhập, crash cưỡng bức trong lúc ghi trên service thật, check đọc toàn bộ dữ liệu hoặc restore toàn hệ thống. Hai restore file đã trùng SHA-256 snapshot; file nguồn hiện thay đổi được phân biệt với phiên bản đã khôi phục. AI thật thành công vẫn tạm hoãn. Xem [giới hạn và bằng chứng cuối](docs/STAGE7-TEST-RESULTS.md).

## 14. Dashboard và demo bền vững (đợt 2–7)

Nếu đã có demo, dùng lại settings/database/admin và [triển khai Đợt 7](docs/DEPLOYMENT-SYSTEMD-USER.md); lệnh tạo demo bên dưới chỉ dành cho lần chuẩn bị mới.

Giao diện tiếng Việt tại `/dashboard`, `/snapshots`, `/audit`, `/schedule`, có login, làm mới/phân trang, trạng thái một phần/cũ và bảo vệ phiên. Chạy trên FastAPI hiện có; Jinja2, Bootstrap/CSS riêng và JavaScript thuần; font/icon/CSS/JS phục vụ local. Mặc định chỉ xem. Đợt 3 có nút backup thật khi server cho phép và trang `/jobs`; không có thao tác timer/AI giả.

```bash
web/.venv/bin/python -m pip install --no-cache-dir -r web/requirements.lock
bash scripts/prepare-web-demo.sh
```

Công cụ chuẩn bị chỉ khi bạn chủ động chạy, tạo workspace mới dưới home ngoài project, hai snapshot thật và settings mới; không ghi đè demo cũ, không tạo admin mặc định, không sửa timer/cấu hình đang dùng. Công cụ in nguyên lệnh init-db, create-admin và serve với đúng đường dẫn; lần sau chỉ dùng lại settings và serve. Xem [hướng dẫn từng bước](docs/DASHBOARD.md), [kết quả và giới hạn kiểm thử](docs/DASHBOARD-TEST-RESULTS.md), [ảnh tổng quan](docs/screenshots/dashboard.png).

### Sao lưu từ web (đợt 3)

Dùng lại settings và admin hiện có: dừng web/worker, chạy `backup-db` tạo bản sao SQLite nhất quán rồi `migrate-db`; chỉ thêm bảng/index có phiên bản, không tạo lại tài khoản hay xóa phiên. Chủ động thêm `allow_backup_jobs: true` vào settings demo đã chọn. Hai terminal dùng cùng `BACKUPWEB_SETTINGS`, một chạy `python -m app.manage serve`, một chạy `python -m app.manage worker` bằng Python trong `web/.venv` và `PYTHONPATH` trỏ `web`.

Xem [lệnh đầy đủ, API, xử lý gián đoạn và giới hạn](docs/WEB-JOBS.md). Luồng trình diễn: đăng nhập → xác nhận nguồn/kho → tạo yêu cầu → worker gọi Bash/Restic → xem mã thoát và snapshot → mở danh sách Snapshot/Tổng quan để đọc kết quả mới. Job tồn tại qua restart web/đăng xuất; không tự chạy lại job đã bắt đầu, không tự unlock. Bằng chứng thực tế và ảnh ở [nghiệm thu đợt 3](docs/WEB-JOBS-TEST-RESULTS.md).

### Duyệt file và khôi phục (đợt 4)

Từ Snapshot chọn **Xem file**, dùng các cấp đường dẫn để duyệt đúng dữ liệu Restic. Khi bật riêng `allow_restore_jobs: true`, có thể khôi phục toàn bộ hoặc một file/thư mục qua cùng worker. Server tạo target mới dưới `restore_dir`, không ghi đè nguồn, không nhận đường dẫn đích tùy ý. Job cố định ID snapshot đầy đủ, giữ `--verify`, kết quả và audit đúng tương quan. Nguồn hiện tại đã bị xóa vẫn khôi phục được bản cũ.

Đợt 4 đã thêm bảng restore và giữ admin/session/rate-limit cùng backup jobs. Lệnh `migrate-db` hiện nâng lên schema 5; sao lưu DB trước và làm theo hướng dẫn đợt 5 bên dưới. Không tạo lại demo hoặc tài khoản. [Hướng dẫn hai terminal, bật quyền độc lập, tìm kết quả/hash và xử lý gián đoạn](docs/WEB-RESTORE.md); [nghiệm thu, file thay đổi và ảnh](docs/WEB-RESTORE-TEST-RESULTS.md).


### Chính sách, lịch và bảo trì (đợt 5)

Trang `/policy` xem nguồn/kho đã lọc và sửa ngưỡng/bốn giá trị retention qua Bash, có preview (xem trước), xác nhận và fingerprint (dấu vân tay cấu hình). `/schedule` kiểm tra định nghĩa, lệnh thực thi có hiệu lực và override trước điều khiển; không ghi đè unit chưa chứng thực hoặc thuộc cấu hình khác. Check hai chế độ và retention dry-run dùng worker chung; danh sách dự kiến giữ/xóa lấy trực tiếp từ Restic, không xóa snapshot.

Ba quyền mới `allow_policy_changes`, `allow_schedule_control`, `allow_maintenance_jobs` **mặc định false**, độc lập backup/restore. Schema **5** chỉ thêm bảng quản trị, giữ tài khoản/phiên và jobs cũ. Chưa tự đổi settings, nâng DB hoặc chạm timer đang dùng. [Lệnh nâng cấp demo/admin cũ, hai terminal, quyền, hoàn nguyên và giới hạn](docs/WEB-MANAGEMENT.md); [kết quả kiểm thử đợt 5](docs/WEB-MANAGEMENT-TEST-RESULTS.md).

![Chính sách và bảo trì kho](docs/screenshots/policy-maintenance.png)


### AI hỗ trợ phân tích sự cố (đợt 6)

Trong chi tiết tác vụ đã kết thúc, **Trợ lý phân tích sự cố** cho xem trước dữ liệu đã lọc rồi xác nhận gửi Gemini. Kết quả tiếng Việt theo schema, dẫn mã bằng chứng, lưu riêng và có trang rộng để xem lại. AI không thực thi lệnh, không sửa tác vụ/chính sách/lịch hoặc tự chạy lại. Job cũ không có log thô vẫn được ghi rõ thiếu dữ liệu; không suy ra nguyên nhân từ riêng mã thoát/số byte stderr.

`allow_ai_analysis=false` mặc định, độc lập các quyền khác; model do server chọn, key đọc từ file riêng ngoài project/nguồn/kho. Schema **6** chỉ thêm bảng AI, giữ admin/phiên và toàn bộ jobs. Không tự migration hoặc bật AI trên demo đang dùng. [Nâng cấp demo/admin cũ, tự tạo file key kín, chọn model và thử Gemini thật](docs/WEB-AI.md); [kết quả, giới hạn và ảnh kiểm thử bằng provider giả](docs/WEB-AI-TEST-RESULTS.md).
