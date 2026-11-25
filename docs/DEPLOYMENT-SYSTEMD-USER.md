# Triển khai Restic Backup Console bằng systemd người dùng — Đợt 7

Bộ triển khai dùng lại database, quản trị viên và settings hiện có. Không tạo demo, không migration hoặc chạy Gemini. **Máy demo đã được người dùng chuyển sang systemd và nghiệm thu sau reboot/đăng nhập**, được đối chiếu chỉ đọc ngày 24/11/2026; xem [báo cáo cuối](STAGE7-TEST-RESULTS.md). Hướng dẫn bên dưới dành cho lần cài/chuyển đổi khác; không cài/start thêm khi hai unit đã active. Bộ triển khai web/worker không tự đổi timer backup.

## 1. Thành phần và giới hạn

Worker là tiến trình xử lý hàng đợi; CLI là giao diện dòng lệnh; heartbeat là tín hiệu còn hoạt động. Manifest là tệp ghi nhận các unit và hash (dấu vân tay nội dung) để phát hiện thay đổi trước khi gỡ hoặc hoàn nguyên.

| Unit | Vai trò | Dừng có kiểm soát |
| --- | --- | --- |
| `backupctl-web.service` | Web tại `127.0.0.1`, cổng trong `origin` | SIGTERM; tối đa 150 giây để yêu cầu đang xử lý kết thúc |
| `backupctl-worker.service` | Worker đọc hàng đợi SQLite có khóa độc quyền | SIGTERM cho worker; worker dừng nhóm CLI, lưu `interrupted`; tối đa 45 giây |
| `backupctl.service` / `backupctl.timer` | CLI backup theo lịch đã có | Bộ triển khai web/worker không thay đổi hai unit này |

Service là đơn vị chạy tiến trình; timer là đơn vị đặt lịch. User service thuộc tài khoản đăng nhập, dùng `systemctl --user`; system service thuộc trình quản lý cấp máy. Không dùng `sudo systemctl` cho các unit trong tài liệu này. Chỉ hỗ trợ một cặp web/worker cho một tài khoản; công cụ không thêm tên tùy ý để chạy song song nhiều cấu hình.

Hai service độc lập, không có `Requires=` hoặc `PartOf=` ràng buộc web phải dừng theo worker. `Restart=on-failure`, chờ 5 giây, tối đa 3 lần khởi động trong 60 giây. Việc systemd khởi động lại **tiến trình** không đồng nghĩa tự chạy lại job đã bắt đầu. Khóa, phục hồi audit và quy tắc chặn job `interrupted` chưa đối chiếu vẫn do worker hiện có thực hiện; không tự unlock kho.

`KillMode=mixed` gửi SIGTERM trước cho tiến trình chính, cho worker cơ hội dọn nhóm CLI và commit; nếu không dừng được, systemd kết thúc cả nhóm kiểm soát sau thời gian chờ. Đây là thời hạn **dừng service**, không sửa thời hạn job hoặc Gemini. Không thêm `ProtectHome`, `PrivateTmp`, `ProtectSystem` hay hạn chế bus chưa được kiểm chứng. Xem [quy tắc dừng systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html), [restart và thời hạn service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html).

Unit dùng đường dẫn tuyệt đối tới Python **trong venv**, `WorkingDirectory` của project và `ExecStart=/usr/bin/env -i ...`. Danh sách môi trường chứa `PYTHONPATH`, `BACKUPWEB_SETTINGS`, HOME/USER/PATH, locale, XDG và bus đúng tài khoản. `env -i` ngăn biến `BACKUPWEB_*`, proxy hoặc SDK cũ trong user manager trở thành nguồn settings thứ hai. Không cần `source activate`, shell tương tác, `EnvironmentFile` hoặc nội dung key/password. Môi trường CLI con tiếp tục do `CliAdapter` kiểm soát, gồm `XDG_STATE_HOME` đúng `backup_state` trong settings. [Quy tắc môi trường systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).

Kiểm tra trước triển khai chỉ đọc settings/config, metadata quyền và SQLite ở `mode=ro`; không mở file key/password, không khởi tạo DB/lock, không truy vấn repository. Vì vậy vẫn cần kiểm tra nguồn/kho trong dashboard trước demo. Công cụ cần user manager truy cập được, database schema 6 và đúng một admin hiện có; cần ít nhất một quyền tác vụ đang bật để worker có thể chạy. Không tự bật quyền. File settings phải riêng tư 600/400, database phải riêng tư và ghi được (thường 600), runtime 700, thuộc tài khoản hiện tại; `account_home` phải đúng thư mục nhà tài khoản.

## 2. Xem trước khi web/worker terminal còn chạy

Mở terminal quản trị thứ ba; giữ hai terminal hiện tại. Các biến dưới đây dành riêng cho demo hiện có, không được nhúng vào template dùng chung:

```bash
cd /home/tranvanvu/restic-backup-project
PROJECT=/home/tranvanvu/restic-backup-project
SETTINGS=/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json
console_deploy() {
  PYTHONPATH="$PROJECT/web" "$PROJECT/web/.venv/bin/python" \
    -m app.deploy_user "$@" --settings "$SETTINGS"
}
PYTHONPATH="$PROJECT/web" "$PROJECT/web/.venv/bin/python" -m app.deploy_user --help
console_deploy preview
```

`preview` không cài/start/enable; `port_busy=true` và `worker_lease_held=true` là dự kiến khi đang chạy terminal. `pending_jobs` đếm queued/running theo ba bảng; `ai_running_before_deadline` báo lượt AI còn trong hạn. Không in payload, mật khẩu, session hay nội dung key. Các trường `services`, `existing_files` giúp phát hiện unit cùng tên. Không xem trạng thái `active` đơn thuần là bằng chứng web/worker đã sẵn sàng.

Muốn xem hai file sinh ra, chọn **thư mục chưa tồn tại**:

```bash
PREVIEW_DIR="$HOME/.local/state/backupctl-console-preview-$(date +%Y%m%d-%H%M%S)"
console_deploy preview --output "$PREVIEW_DIR"
cat "$PREVIEW_DIR/backupctl-web.service" "$PREVIEW_DIR/backupctl-worker.service"
```

Công cụ dùng parser `systemd-analyze --user verify` thật với đường dẫn tìm unit tạm và ba target nền tối thiểu. Đây là kiểm tra cú pháp hai file; không kiểm chứng đồ thị dependency thực tế, chính sách bus hay khả năng boot. Không nạp unit vào manager trong bước này.

## 3. Chuyển từ terminal sang service

1. Ngừng gửi job mới. Chờ backup/restore/check/đổi chính sách và mọi lượt AI đang xử lý kết thúc. Chạy lại `console_deploy preview`; `pending_jobs` phải bằng 0, AI còn hạn bằng 0. Nếu có job `interrupted`, đối chiếu audit/kho theo tài liệu tác vụ; không tự gửi lại hoặc unlock.
2. Trong **đúng terminal chạy web**, nhấn Ctrl+C và chờ lệnh kết thúc. Trong **đúng terminal worker**, nhấn Ctrl+C và chờ kết thúc. Không dùng PID đã ghi trong báo cáo để kill; không dùng `pkill python`, `killall` hoặc tìm chuỗi rồi kill hàng loạt.
3. Xác minh tiến trình và chạy lại preview:

```bash
ps -eo pid,ppid,lstart,args | rg '[p]ython.*-m app.manage (serve|worker)'
ss -ltnp 'sport = :8000'
console_deploy preview
```

Cổng phải trống, khóa worker phải được nhả và hàng đợi không còn queued/running. Nếu vẫn giữ khóa, có thể cây tác vụ con cũ còn sống: xác định đúng nguồn, chờ hoặc đối chiếu; không xóa `worker.lock` để vượt khóa. Kiểm tra chỉ là ảnh chụp tại một thời điểm; không mở lại terminal server/worker trong khi chuyển đổi. Khóa worker hiện có vẫn chặn worker trùng lúc khởi động.

4. Cài lần đầu, tên mới chưa tồn tại:

```bash
UNIT_BACKUP="$HOME/.local/state/backupctl-console-backups/install-$(date +%Y%m%d-%H%M%S)"
console_deploy install --backup-dir "$UNIT_BACKUP"
systemctl --user start backupctl-worker.service
systemctl --user start backupctl-web.service
systemctl --user status backupctl-web.service backupctl-worker.service --no-pager
curl --fail --silent --output /dev/null http://127.0.0.1:8000/login
journalctl --user -u backupctl-web.service -u backupctl-worker.service -n 80 --no-pager
```

Installer chỉ ghi hai file và manifest vào `~/.config/systemd/user`, sao lưu trước và `daemon-reload`. Nó **không start/enable**. Unit trùng tên cần `--replace` rõ ràng và backup mới; unit bị mask, symlink, drop-in riêng/chung hoặc fragment ngoài thư mục này bị từ chối để đối chiếu thủ công. Thư mục unit không được cho nhóm/người khác ghi. Không ghi đè unit khác hoặc tự di chuyển drop-in.

5. Mở `http://127.0.0.1:8000/login`, đăng nhập **Vu bằng mật khẩu hiện có**. Kiểm tra worker sẵn sàng trên Tổng quan/Tác vụ, đúng kho và nguồn. Không tạo admin mới. Chỉ sau khi xác minh khởi động thành công, nếu muốn tự khởi động cùng user manager:

```bash
systemctl --user enable backupctl-web.service backupctl-worker.service
systemctl --user is-enabled backupctl-web.service backupctl-worker.service
systemctl --user is-active backupctl-web.service backupctl-worker.service
```

`enabled` là cấu hình tự khởi động theo target, `active` là đang chạy bây giờ; một trạng thái không chứng minh trạng thái kia. `Type=exec` xác nhận thực thi được chương trình, chưa chứng minh HTTP hay heartbeat. Không dùng `enable --now` trước khi đã dừng terminal cũ.

## 4. Vận hành, nạp bản vá và khởi động lại máy

```bash
systemctl --user status backupctl-web.service backupctl-worker.service --no-pager
journalctl --user -u backupctl-web.service -b --no-pager
journalctl --user -u backupctl-worker.service -b --no-pager
journalctl --user -u backupctl-web.service -u backupctl-worker.service -f
systemctl --user restart backupctl-web.service
```

Restart web không buộc worker dừng; job đã nhận vào DB tiếp tục do worker xử lý. Chờ AI đang chạy kết thúc trước khi restart web. Nạp thay đổi worker: ngừng nhận job, đợi job xong, rồi `systemctl --user restart backupctl-worker.service`. Dừng worker khi đang chạy có thể tạo `interrupted`, không phải thao tác tạm dừng có thể tiếp tục. Các ca gián đoạn job đã được kiểm thử tiến trình trong runtime riêng. Khởi động sau reboot/đăng nhập và restart service thật đã được đối chiếu trong báo cáo cuối; chưa tiêm crash trong lúc service thật đang ghi.

Không bật debug SDK/HTTP để tìm lỗi. Journal chứa log ứng dụng đã lọc; không đưa nguyên settings, file key, cookie, raw response hoặc traceback nhạy cảm vào báo cáo. Dữ liệu journal có thể không giữ qua reboot tùy cấu hình máy; khi bàn giao nên chủ động lưu log cần thiết vào file quyền 600.

Sau reboot, đăng nhập tài khoản Ubuntu này, kiểm tra `systemctl --user is-active ...`, HTTP và heartbeat. `WantedBy=default.target` chỉ có tác dụng nếu đã enable và user manager chạy. Kiểm tra:

```bash
loginctl show-user "$USER" -p State -p Linger
systemctl --user is-system-running
systemctl --user list-timers --all backupctl.timer
```

Lingering là giữ user manager chạy khi chưa đăng nhập/đã đăng xuất và có thể khởi động cùng máy. Máy khảo sát có `Linger=no`; không cam kết chạy khi chưa đăng nhập. Nếu cần máy chạy không có phiên đăng nhập, người quản trị tự quyết định chính sách lingering; Đợt 7 không bật hoặc dùng sudo. Máy tắt không thể backup. `Persistent=true` có thể bù một lần lịch bị lỡ khi timer được kích hoạt lại, không tạo đầy đủ từng bản sao cho thời gian máy tắt.

## 5. Thay unit, gỡ và hoàn nguyên

Đầu tiên ngừng gửi job, chờ hoàn tất; dừng web để tránh yêu cầu mới, dừng worker, ghi nhận trạng thái enabled/active ban đầu rồi disable. Giữ nguyên settings để công cụ đọc đúng runtime trong suốt thao tác.

```bash
systemctl --user stop backupctl-web.service
systemctl --user stop backupctl-worker.service
systemctl --user disable backupctl-web.service backupctl-worker.service
console_deploy preview
```

Thay unit đã có, có sao lưu:

```bash
REPLACE_BACKUP="$HOME/.local/state/backupctl-console-backups/replace-$(date +%Y%m%d-%H%M%S)"
console_deploy install --replace --backup-dir "$REPLACE_BACKUP"
```

Hoặc gỡ (chỉ nhận file còn khớp manifest do công cụ tạo):

```bash
REMOVE_BACKUP="$HOME/.local/state/backupctl-console-backups/remove-$(date +%Y%m%d-%H%M%S)"
console_deploy uninstall --backup-dir "$REMOVE_BACKUP"
```

Không chạy cả hai lựa chọn liên tiếp nếu không có mục đích. `uninstall` không xóa DB, repo, restore, settings, key, backup hoặc timer. File khóa triển khai rỗng được giữ trong thư mục unit. Mỗi backup chứa `backup.json` quyền 600, nội dung trước thay đổi của đúng ba file (hai unit và manifest), đích và hash trạng thái sau thay đổi; thư mục 700. Khi hoàn nguyên, nội dung trước đó được trả vào file quyền 600 thuộc tài khoản triển khai; không phục hồi quyền chia sẻ của unit cũ. Không sửa hoặc công khai file backup vì unit cũ do người dùng tạo có thể chứa thông tin riêng.

Hoàn nguyên **đúng thao tác vừa thực hiện**, truyền lại thư mục backup đã ghi nhận, ví dụ sau thay unit:

```bash
console_deploy rollback --backup-dir "$REPLACE_BACKUP"
```

Nếu file hiện tại đã bị sửa thêm hoặc backup thuộc đích khác, công cụ từ chối ghi đè. Nếu daemon-reload thất bại khi cài/gỡ, công cụ trả lại nội dung trước thay đổi và thử nạp lại; lỗi nạp lại lần hai được báo chưa xác minh. Kiểm tra `systemctl --user cat ...` và journal trước bước tiếp. Sau hoàn nguyên, tự trả enabled/active đúng trạng thái đã ghi nhận; công cụ không khởi chạy unit cũ ngoài ý muốn. Với lần cài đầu, rollback về trạng thái trước cài sẽ gỡ hai unit mới.

Trở về terminal chỉ sau khi service đã dừng/disable và cổng/khóa trống. Hai terminal riêng dùng cùng settings, với môi trường sạch:

```bash
PROJECT=/home/tranvanvu/restic-backup-project
SETTINGS=/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json
cd "$PROJECT"
env -i HOME="$HOME" USER="$USER" PATH=/usr/local/bin:/usr/bin:/bin \
  LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUNBUFFERED=1 \
  PYTHONPATH="$PROJECT/web" BACKUPWEB_SETTINGS="$SETTINGS" \
  "$PROJECT/web/.venv/bin/python" -m app.manage serve
```

Trong terminal thứ hai chạy cùng khối nhưng thay đúng `serve` bằng `worker`. Không chạy fallback này trong khi service vẫn hoạt động. CLI con tự xác định bus đúng tài khoản.

## 6. Sự cố thường gặp

| Hiện tượng | Kiểm tra / cách xử lý |
| --- | --- |
| Không kết nối user bus | Đúng phiên đăng nhập/tài khoản; kiểm tra `/run/user/$(id -u)/bus`, `loginctl`; không thay bằng system service |
| Cổng đã dùng | `ss -ltnp`, đối chiếu cmdline và terminal/service đang giữ; không chạy server thứ hai |
| Khóa worker còn giữ | Đợi cây tác vụ cũ kết thúc; không xóa file khóa; kiểm tra journal worker |
| Worker báo blocked | Đối chiếu job interrupted/audit trước khi dùng quy trình review hiện có; không tự retry/unlock |
| Settings hoặc DB bị từ chối | File phải riêng tư, đúng tài khoản, schema 6; không init/migrate để vượt kiểm tra |
| Collision/drop-in/mask | Xem `systemctl --user cat` và FragmentPath/DropInPaths; lưu nguyên bản, xử lý thủ công; không dùng `--replace` để bỏ qua drop-in |
| `start-limit-hit` | Sửa nguyên nhân trong journal trước; khi đã sửa, chủ động `systemctl --user reset-failed backupctl-web.service backupctl-worker.service` rồi start |
| Web active nhưng worker chưa sẵn sàng | Kiểm tra heartbeat/quyền tác vụ/DB dùng chung; không nhận active là ready, không mở thêm worker |
| Repo/nguồn không truy cập được | Kiểm tra mount và quyền tài khoản; bộ unit không thêm sandbox chặn dữ liệu; không dùng root để chạy thay |

Timer khác phạm vi, nghiệm thu và hoàn nguyên: [hướng dẫn timer Đợt 7](TIMER-ACCEPTANCE.md). Checklist demo và phần còn thiếu: [nghiệm thu vận hành](OPERATIONS-ACCEPTANCE.md).
