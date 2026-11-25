# Xác minh phạm vi, nghiệm thu và hoàn nguyên timer — Đợt 7

Đã đối chiếu nghiệm thu timer thật trên máy demo ngày **24/11/2026 lúc 22:25:34 +07**. Người dùng đã bật/thử/trả lịch; lần cập nhật tài liệu này chỉ đọc journal, audit, SQLite, unit và snapshot, không kích hoạt thêm backup hoặc thay lịch. Bằng chứng thật ở mục 1 tách biệt kiểm thử systemd mô phỏng trước đó.

## 1. Kết quả timer thật và trạng thái cuối

[Bằng chứng đã lọc](test-output/stage7-live-acceptance.json) và [báo cáo đầy đủ](STAGE7-TEST-RESULTS.md) đối chiếu ba nguồn: journal service, audit đúng scope và snapshot đọc trực tiếp trong repository demo. CLI PID trong audit run ID trùng dòng journal cùng invocation (mã một lần chạy service), không nhầm PID của Restic con với Bash.

| Service bắt đầu → kết thúc (+07) | Snapshot | Audit | PID CLI / invocation |
| --- | --- | --- | --- |
| 22:05:21.500 → 22:05:22.579 | `13f3dc8d` | 22:05:22, success, mã 0 | 28715 / `7f5d3d5117f34adf9c3579ed4a113b3e` |
| 22:09:17.238 → 22:09:18.277 | `b3d4be0a` | 22:09:18, success, mã 0 | 30723 / `567f500fd6254375a178bf23a82e96a4` |

Lịch thử đã lưu trong job là **22:08**, timer bắt đầu 22:05:21.498; lần đầu backup chạy ngay sau bật timer, không phải lịch OnCalendar 22:05. Lần hai khớp dấu thời gian Persistent `stamp-backupctl.timer` lúc **22:09:17.237547**, sau giờ thử 22:08 trong cửa sổ delay/accuracy. Không tự quy kết nguyên nhân riêng của lượt chạy sớm khi không có log giải thích; giữ nguyên chuỗi thời gian thật. Snapshot lượt hai không có ID trực tiếp trong dòng journal, nên nối bằng PID/invocation → audit → snapshot; không dựng dòng log còn thiếu.

Trạng thái kiểm tra cuối:

- `scope=matched`, `reason=verified`; config `demo-20261124-093104-ObXYZy/control/config.json`, state `demo-20261124-093104-ObXYZy/state/backupctl`, repository và hai nguồn đúng demo.
- `OnCalendar=*-*-* 02:00:00`, `disabled`, `inactive/dead`, delay 300 giây, accuracy 60 giây, Persistent=true, không drop-in được nạp.
- Tắt timer hoàn tất **22:11:36**; lịch trung gian 14:00 lúc 22:12:34 đã được job `22661978-bb96-4353-acfc-503ac790f93c` trả đúng **02:00 lúc 22:17:05**.
- Bản `managed-before.json` / `managed-final.json` tại `~/.local/state/backupctl-timer-backups/demo.7iOnTO` đều ghi matched, 02:00, disabled/inactive. Đã trả giờ và trạng thái bật/chạy; **giữ bộ unit demo**, không trả hai unit cũ khác config.

`ExecMainStartTimestamp` và `LastTriggerUSec` hiện rỗng sau các lần nạp lại unit không thay thế bằng chứng journal/audit đã lưu. Không dùng riêng `Result=success` hoặc `ExecMainStatus=0` mặc định để chứng minh đã chạy. Hai snapshot có ID đầy đủ và thời điểm trong JSON bằng chứng. Không chạy thêm backup/check/restore/retention để đối chiếu tài liệu này.

Các phần 3–7 bên dưới là quy trình tham khảo cho lần vận hành/chuyển đổi khác; máy hiện đã matched thì không thực hiện lại phần cài mới. Phương án trả unit cũ chỉ dành cho quyết định hoàn nguyên có chủ đích, sẽ khiến scope demo không còn matched.

## 2. Mốc khảo sát trước chuyển đổi — lịch sử

Ở mốc ban đầu trước 20:40 ngày 24/11/2026, user manager truy cập được; timer/service nằm trong `~/.config/systemd/user`, không có drop-in được manager báo tại thời điểm đọc.

| Thuộc tính | Unit ở mốc ban đầu | Cấu hình demo cần quản lý |
| --- | --- | --- |
| CLI | `/home/tranvanvu/restic-backup-project/backupctl.sh` | Cùng CLI |
| `ExecStart --config` | `/home/tranvanvu/.config/backupctl/config.json` | `/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/control/config.json` |
| `XDG_STATE_HOME` | `/home/tranvanvu/.local/state` | `/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/state` |
| Mẫu service | Mẫu CLI cũ, gọi Bash trực tiếp | Mẫu có `# backupctl-web-managed-v5`, môi trường sạch và argv đã xác minh |
| Timer | `disabled`, `inactive/dead` | Giữ trạng thái ban đầu cho đến khi người dùng chủ động nghiệm thu |
| Lịch | `*-*-* 02:00:00` | Giữ 02:00 sau demo |
| Độ trễ / độ chính xác / bù lịch lỡ | 5 phút / 1 phút / `Persistent=yes` | Cùng giá trị mặc định |

Mốc lịch sử này là **khác phạm vi đã xác minh ở đường dẫn config và state**, không phải lỗi xác thực Gemini hay do timer đang tắt. Cùng CLI và cùng lịch chưa đủ chứng minh cùng cấu hình/kho. Không đọc password hay nội dung file key để kết luận này.

Phân biệt ba trường hợp: `matched` là bộ kiểm tra hiện có xác minh đúng cả định nghĩa và thuộc tính đang nạp; `unverified` có thể do khác định nghĩa, effective properties, drop-in hoặc thiếu bằng chứng; `unreachable` là không truy vấn được user manager/bus. Không chuyển `unverified` thành `matched` chỉ bằng sửa nhãn UI. Hai đường dẫn khác nhau là bằng chứng của mốc ban đầu. Sau chuyển đổi, lần đối chiếu cuối đã gọi riêng hàm kiểm tra scope và nhận matched; không xem bảng lịch sử này là trạng thái hiện tại.

## 3. Chuẩn bị lệnh đúng demo

Các khối bên dưới chỉ dành cho demo hiện có. Không gọi `schedule install` cũ trên unit đang có: lệnh đó không phải cơ chế tiếp quản unit đã được web chứng thực. Không thêm tên `backupctl-demo.timer`: CLI/web hiện quản lý cố định `backupctl.service` và `backupctl.timer`, đổi tên sẽ làm mất quản lý qua giao diện.

```bash
PROJECT=/home/tranvanvu/restic-backup-project
DEMO=/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy
demo_cli() {
  env -i HOME="$HOME" PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" \
    XDG_STATE_HOME="$DEMO/state" XDG_RUNTIME_DIR="/run/user/$(id -u)" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus" \
    BACKUPCTL_RESTIC=/usr/bin/restic BACKUPCTL_MANAGED_CLI_PATH="$PROJECT/backupctl.sh" \
    /usr/bin/bash --noprofile --norc "$PROJECT/backupctl.sh" \
    --config "$DEMO/control/config.json" "$@"
}
demo_cli schedule inspect --json
systemctl --user show backupctl.service backupctl.timer --no-pager \
  -p FragmentPath,DropInPaths,ExecStart,WorkingDirectory,ActiveState,SubState,UnitFileState \
  -p TimersCalendar,RandomizedDelayUSec,AccuracyUSec,Persistent
```

Không đăng log toàn bộ môi trường hoặc cấu hình lên nơi công khai. Nếu bus không truy cập được, sửa phiên đăng nhập trước; không suy ra unit absent và không cài chồng.

## 4. Lựa chọn giữ timer cũ

Giữ nguyên unit và trạng thái hiện có. Web vẫn xem thông tin lịch nhưng chặn điều khiển khi scope chưa xác minh. Sao lưu/khôi phục/check qua worker không cần timer được tiếp quản. Khi bật timer cũ bằng tay sau này, nó phục vụ config cũ, không tự đổi sang demo. Ghi rõ giới hạn này khi trình bày, không nhận nghiệm thu timer cho kho demo.

## 5. Lựa chọn chuyển có sao lưu sang demo

Chỉ thực hiện nếu bạn muốn thay phạm vi của **timer dùng chung cho tài khoản này**. Trước tiên đợi mọi job hoàn tất, kiểm tra `backupctl.service` không đang chạy. Nếu xuất hiện drop-in, fragment ngoài đúng hai file ở dưới hoặc symlink, dừng quy trình này để kiểm kê/sao lưu riêng; không di chuyển drop-in chung của các service khác. Quy trình cụ thể dưới đây áp dụng trạng thái **trước chuyển đổi** đã khảo sát: hai file thường, không drop-in, timer disabled/inactive. Không chạy lại để ghi đè bộ unit demo matched hiện có.

Ghi trạng thái và bản gốc trước mọi thay đổi:

```bash
umask 077
mkdir -p "$HOME/.local/state/backupctl-timer-backups"
TIMER_BACKUP=$(mktemp -d "$HOME/.local/state/backupctl-timer-backups/demo.XXXXXX")
systemctl --user show backupctl.service backupctl.timer --no-pager \
  -p Id,FragmentPath,DropInPaths,ActiveState,SubState,UnitFileState \
  -p TimersCalendar,RandomizedDelayUSec,AccuracyUSec,Persistent,ExecStart \
  > "$TIMER_BACKUP/before.properties"
cp -p -- "$HOME/.config/systemd/user/backupctl.service" "$TIMER_BACKUP/backupctl.service"
cp -p -- "$HOME/.config/systemd/user/backupctl.timer" "$TIMER_BACKUP/backupctl.timer"
sha256sum "$TIMER_BACKUP/backupctl.service" "$TIMER_BACKUP/backupctl.timer" \
  > "$TIMER_BACKUP/before.sha256"
```

Ghi lại đường dẫn `$TIMER_BACKUP` để dùng khi hoàn nguyên; không tạo lại biến này giữa quy trình. Kiểm tra `before.properties`: phải đúng trạng thái và các đường dẫn vừa xác minh. Dừng timer để không phát sinh lần kích hoạt mới, **không stop/kill service backup đang chạy**. Nếu service đang chạy, chờ hoàn tất và kiểm tra lại trước bước di chuyển.

```bash
systemctl --user disable --now backupctl.timer
systemctl --user is-active backupctl.service
```

`is-active` trả mã khác 0 khi inactive là dự kiến; chỉ tiếp tục khi không active/activating/deactivating. Không dùng shell `set -e` để hiểu nhầm trạng thái inactive thành lỗi dữ liệu.

```bash
mv -- "$HOME/.config/systemd/user/backupctl.service" "$TIMER_BACKUP/original.service"
mv -- "$HOME/.config/systemd/user/backupctl.timer" "$TIMER_BACKUP/original.timer"
systemctl --user daemon-reload
demo_cli schedule inspect --json
```

Phải nhận `state=absent` trước khi cài mới. Nếu còn unit ở đường dẫn khác, mask hoặc drop-in, dừng và hoàn nguyên; không ghi đè. Trong web, vào **Lịch sao lưu**, xem trước/cài unit cho cấu hình hiện tại, chọn 02:00 và xác nhận **một lần**. Yêu cầu đi qua worker hiện có, không dùng biến môi trường nội bộ để giả job từ terminal. Quyền `allow_schedule_control` phải đã được người dùng chủ động bật trong settings; không bật thêm khi chỉ muốn giữ timer cũ.

Kiểm tra job cài hoàn tất và `demo_cli schedule inspect --json` trả `matched`, config/state đúng demo, timer vẫn disabled/inactive. Nếu không matched thì không enable; đọc lỗi scope và giữ nguyên cơ chế chặn. Khi đã matched, lưu bản managed vừa cài trước bước thử lịch:

```bash
cp -p -- "$HOME/.config/systemd/user/backupctl.service" "$TIMER_BACKUP/managed.service"
cp -p -- "$HOME/.config/systemd/user/backupctl.timer" "$TIMER_BACKUP/managed.timer"
```

## 6. Nghiệm thu timer thật, chỉ khi chủ động cho phép backup

Đây là bước **ghi snapshot thật vào kho demo**, chỉ thực hiện lại khi chủ động muốn một lượt nghiệm thu mới. Hai lần đã thực hiện được đối chiếu ở mục 1; không chạy lại chỉ để cập nhật tài liệu. Ngừng gửi job khác và bảo đảm không có tác vụ interrupted chưa đối chiếu; kiểm tra repo/nguồn/mount và đủ chỗ. Ghi lại phạm vi, lịch, enabled/active **sau khi đã cài managed**; trạng thái đó tách biệt bản timer cũ trước chuyển đổi.

```bash
demo_cli schedule inspect --json > "$TIMER_BACKUP/managed-before.json"
demo_cli snapshots --json > "$TIMER_BACKUP/snapshots-before.json"
demo_cli logs --json --lines 1000 > "$TIMER_BACKUP/audit-before.json"
date '+%Y-%m-%d %H:%M:%S %Z %z' > "$TIMER_BACKUP/test-start.txt"
```

Trong trang Lịch sao lưu, chọn giờ/phút **gần trong tương lai, ví dụ sau 3 phút**, xem trước và xác nhận đổi lịch, rồi xác nhận bật timer. Web hỗ trợ lịch hàng ngày HH:MM; nếu gần qua ngày phải kiểm tra rõ lần kích hoạt tiếp theo và múi giờ. Không tạo drop-in thử nghiệm, vì bộ kiểm tra hiện tại cố ý từ chối mọi drop-in.

```bash
systemctl --user list-timers --all backupctl.timer
systemctl --user show backupctl.timer -p TimersCalendar,NextElapseUSecRealtime,LastTriggerUSec
journalctl --user -u backupctl.service -u backupctl.timer --since '-15 minutes' --no-pager
```

Tính cả `RandomizedDelaySec=300` và `AccuracySec=60`: không kết luận lỗi đúng ngay phút đã chọn; với lịch sau 3 phút, dự trù thêm tối đa khoảng 6 phút và thời gian backup. `Persistent=true` có thể bù lịch lỡ khi bật lại; ghi nhận timestamp thực thay vì giả định chắc chắn chỉ chạy tại phút thử. Máy phải đang bật và user manager còn hoạt động.

Nghiệm thu chỉ đạt nếu service có thời điểm chạy thật, kết quả/exit code phù hợp, audit kết thúc đúng config/kho/nguồn và snapshot mới trong **đúng repository**. CLI/timer backup không xuất hiện như job web mới trong bảng Tác vụ; xem Nhật ký và snapshot. Backup mã 3 là không đầy đủ, không nhận là đầy đủ. Service `Type=oneshot` hoàn tất rồi `inactive/dead` là bình thường; `Result=success` khi chưa có timestamp chạy không đủ làm bằng chứng.

```bash
systemctl --user show backupctl.service \
  -p ActiveState,SubState,Result,ExecMainStatus,ExecMainStartTimestamp,ExecMainExitTimestamp
demo_cli snapshots --json > "$TIMER_BACKUP/snapshots-after.json"
demo_cli logs --json --lines 1000 > "$TIMER_BACKUP/audit-after.json"
```

Không chạy `systemctl start backupctl.service` để thay bằng chứng timer; không retention apply, prune, xóa snapshot hoặc unlock.

## 7. Trả lịch và phạm vi ban đầu

Sau một lần chạy đã đối chiếu, trong web xác nhận tắt timer và trả lịch managed về 02:00. Đợi service backup kết thúc trước mọi thao tác file. Nếu chọn giữ timer demo, trả enabled/active về giá trị `managed-before.json` (lần cài mới là disabled/inactive), kiểm tra `matched`, lưu kết quả. Không thay retention.

Nếu chọn trở về **timer cũ khác cấu hình** như trước khảo sát, cần hoàn nguyên đúng file gốc. Xác minh hai file hiện tại vẫn là bản managed đã cài, không có thay đổi của người khác/drop-in mới; lưu bản hiện tại trước khi trả gốc. Đây là thao tác người dùng chủ động, không chạy tự động từ báo cáo:

```bash
systemctl --user disable --now backupctl.timer
systemctl --user is-active backupctl.service
```

Chỉ tiếp tục khi service inactive, rồi:

```bash
cp -p -- "$HOME/.config/systemd/user/backupctl.service" "$TIMER_BACKUP/final-managed.service"
cp -p -- "$HOME/.config/systemd/user/backupctl.timer" "$TIMER_BACKUP/final-managed.timer"
cp -p -- "$TIMER_BACKUP/backupctl.service" "$HOME/.config/systemd/user/backupctl.service"
cp -p -- "$TIMER_BACKUP/backupctl.timer" "$HOME/.config/systemd/user/backupctl.timer"
systemctl --user daemon-reload
systemctl --user show backupctl.service backupctl.timer --no-pager \
  -p ExecStart,UnitFileState,ActiveState,TimersCalendar,RandomizedDelayUSec,AccuracyUSec,Persistent
```

Máy khảo sát ban đầu là **disabled/inactive** nên giữ như vậy; không enable hoặc start service. Nếu trạng thái khi bạn bắt đầu khác báo cáo, dùng chính `before.properties`: trả enable/disable và active/inactive của timer tương ứng, không tự chạy lại service oneshot đã xong. Việc trả timer cũ active có thể gây bù lịch lỡ, cần chủ động quyết định trước. Đối chiếu hash file với bản gốc. Web demo sẽ lại báo chưa xác minh phạm vi khi timer cũ được trả lại; đó là kết quả đúng.

Nếu cài managed lỗi sau khi di chuyển bản cũ, cũng dùng hai bản gốc và daemon-reload ở trên để phục hồi, giữ backup. Không xóa snapshot mới tạo trong nghiệm thu chỉ để làm lịch sử trông như chưa thử; lưu bằng chứng rõ ràng.
