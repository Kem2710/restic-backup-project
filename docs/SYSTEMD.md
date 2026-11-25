# Quản lý lịch systemd theo người dùng

Đợt 7: [web và worker bằng hai user service](DEPLOYMENT-SYSTEMD-USER.md), [timer và hoàn nguyên](TIMER-ACCEPTANCE.md), [nghiệm thu thật](STAGE7-TEST-RESULTS.md). Timer khác config/state ở mốc khảo sát ban đầu đã được người dùng chuyển sang demo; đã đối chiếu hai snapshot lúc 22:05/22:09, trạng thái cuối matched, 02:00, disabled/inactive. Không chạy `schedule install` bên dưới để ghi đè unit managed hiện có. Phần demo drop-in ở cuối tài liệu này là thao tác CLI thủ công; web cố ý từ chối mọi drop-in và không nhận phạm vi đó là matched.

Đợt 5 bổ sung quản trị lịch **qua web** theo [WEB-MANAGEMENT.md](WEB-MANAGEMENT.md): kiểm tra cả định nghĩa và lệnh hiệu lực, preview/xác nhận, khóa chung và hoàn tác có kiểm chứng. Unit cũ hoặc khác cấu hình không tự được nhận quản lý. Quy trình CLI trực tiếp bên dưới vẫn dành cho quản trị viên chủ động, không tự chạy để nâng cấp web. Kiểm thử đợt 5 dùng systemd giả, không thay timer thật và không chứng minh lịch thật đã kích hoạt.

Service là đơn vị chạy tác vụ; timer là đơn vị đặt lịch gọi service. User manager là trình quản lý systemd của tài khoản, khác trình quản lý hệ thống PID 1. Chạy bằng tài khoản sở hữu cấu hình, kho và password file (file mật khẩu), từ phiên Ubuntu đăng nhập bình thường. CLI không gọi sudo.

Unit (đơn vị quản lý systemd) được sinh với đường dẫn tuyệt đối tới Bash, project, cấu hình và Restic; service không tương tác, đọc password file. Giữ project ở vị trí đã cài hoặc cài lại unit khi di chuyển.

## Cài và điều khiển

```bash
bash backupctl.sh schedule install
bash backupctl.sh schedule status
bash backupctl.sh schedule set-calendar --calendar '*-*-* 03:30:00'
bash backupctl.sh schedule enable
systemctl --user list-timers backupctl.timer
journalctl --user -u backupctl.service -n 50 --no-pager
bash backupctl.sh schedule disable
```

`install` kiểm tra lịch bằng `systemd-analyze calendar`, kiểm tra unit tạm bằng `systemd-analyze verify`, ghi vào `${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user` và reload (nạp lại) manager. Không bật timer. `enable` gọi `enable --now`; `disable` dừng và vô hiệu hóa timer, không hủy service đã chạy. `set-calendar` kiểm tra trước, nạp lại và chỉ restart timer nếu trước đó active. Lịch sai giữ nguyên file cũ. Lỗi reload sau khi cài lịch hợp lệ để lại file đã ghi; sửa phiên làm việc rồi chạy `systemctl --user daemon-reload`.

Mặc định vẫn là **02:00 hằng ngày theo múi giờ máy**, trễ ngẫu nhiên tối đa **5 phút**, độ chính xác 1 phút. Không thay mặc định hoặc độ trễ vận hành để kiểm thử nhanh. Service chỉ backup, không retention (chính sách dọn bản sao). Exit 3 làm service thất bại vì backup không đầy đủ. Mỗi người dùng có một `backupctl.timer`; cài lại bằng `--config` khác đổi cấu hình mà unit trỏ tới. CLI vẫn hỗ trợ nhiều cấu hình cho thao tác thủ công.

## Trạng thái có cấu trúc và nguyên nhân lỗi cũ

```bash
bash backupctl.sh schedule status
bash backupctl.sh schedule status --json
systemctl --user show backupctl.timer -p LoadState -p UnitFileState -p ActiveState -p SubState -p TimersCalendar -p NextElapseUSecRealtime
systemctl --user show backupctl.service -p ActiveState -p Result -p ExecMainStatus -p ExecMainStartTimestamp -p ExecMainExitTimestamp
```

Mã cũ dùng `systemctl status` cho cả timer/service rồi coi mọi mã khác 0 là không kết nối user manager. Service oneshot (chạy một lần rồi kết thúc) trở về `inactive (dead)` sau thành công là bình thường nhưng `systemctl status` có thể trả 3. Do đó thông báo cũ `systemd user command failed. Use an Ubuntu login session...` không chứng minh lỗi kết nối.

Mã mới kiểm tra bus (kênh giao tiếp với manager) riêng, rồi đọc `systemctl show` theo từng unit; không phân tích câu hiển thị phụ thuộc ngôn ngữ. Lịch và lần kích hoạt tiếp theo lấy từ thuộc tính manager. Timestamp (mốc thời gian) rỗng, 0, n/a hoặc `(null)` được trả `null`/chưa có, không chuyển thành ngày giả.

| Dữ liệu | Ý nghĩa |
|---|---|
| `manager=not_available` | Không có systemctl; `schedule status` trả 69 |
| `manager=unreachable` | Không kết nối manager; trả 70 |
| `timer.state=not_installed` | LoadState=not-found; truy vấn thành công, trả 0 |
| `unit_file_state=disabled`, `state=inactive` | Đã cài nhưng tắt/chưa chờ; trả 0 |
| `unit_file_state=enabled`, `state=waiting` | Timer đang chờ lịch; trả 0 |
| `service.state=not_run_in_current_manager` | Manager không có timestamp lần chạy; không khẳng định chưa từng chạy trong lịch sử |
| `service.state=running` | Active/activating/deactivating; đang thực thi hoặc chuyển trạng thái |
| `service.state=succeeded`, `active_state=inactive` | Có timestamp và Result=success, mã chính 0; chạy xong bình thường |
| `service.state=failed` | ActiveState=failed, Result lỗi hoặc mã chính khác 0 |
| `state=query_failed` | Lỗi show/phản hồi không đủ thuộc tính; trả 70 |

Lệnh xem trạng thái trả 0 khi truy vấn thành công, kể cả service failed; lỗi vận hành thể hiện trong JSON/chữ. Lệnh điều khiển vẫn giữ mã lỗi systemctl. Manager có thể quên timestamp sau khởi động/nạp lại; `Result=success` và `ExecMainStatus=0` mặc định không chứng minh có lần chạy. Unit là phạm vi chung tài khoản; status tổng hợp không suy ra kho/cấu hình đang xem đã được backup chỉ từ service success.

Lần đọc thực tế khi phát triển bản bổ sung: timer `disabled/inactive`, lịch 02:00; service `inactive`, Result=success, timestamp rỗng. Không bật lại timer để kiểm chứng. Người dùng đã cung cấp bằng chứng chạy thật trước đó; xem TEST-RESULTS.md để phân biệt nguồn bằng chứng.

## Đăng xuất, khởi động và tắt máy

Lingering là cơ chế giữ user manager hoạt động sau đăng xuất và khởi động từ lúc bật máy. Nếu chưa bật, manager thường bắt đầu lúc đăng nhập và có thể dừng khi hết phiên, tùy chính sách máy. Người dùng/quản trị viên chủ động chọn:

```bash
loginctl show-user "$USER" -p Linger
loginctl enable-linger "$USER"
# If local policy requires an administrator, the user can explicitly run:
# sudo loginctl enable-linger "$USER"
```

Ứng dụng không đổi thiết lập này. Có thể hoàn tác bằng `loginctl disable-linger "$USER"` khi có quyền. Home mã hóa chưa mount trước đăng nhập hoặc ổ ngoài chỉ được phiên desktop mount vẫn có thể ngăn truy cập. Phải đảm bảo các đường dẫn sẵn sàng; guard (điều kiện chặn) từ chối kho ngoài chưa mount.

Máy tắt thì không backup. `Persistent=true` ghi nhận lịch bị lỡ và có thể chạy bù một lần khi timer/user manager hoạt động lại, có độ trễ ngẫu nhiên. Không tạo lại từng bản sao đã bỏ lỡ trong lúc tắt. Timer mặc định không đánh thức máy ngủ/tắt.

## Kiểm tra file khi không có manager

```bash
units_dir=$(mktemp -d /tmp/backupctl-units.XXXXXX)
bash backupctl.sh schedule render --output "$units_dir"
systemd-analyze verify --man=no "$units_dir/backupctl.service" "$units_dir/backupctl.timer"
```

`render` chỉ tạo/kiểm tra file trong thư mục đã chọn; không gọi systemctl, không cài vào unit người dùng, không bật timer. Kiểm tra offline (không cần manager hoạt động) dùng phạm vi hệ thống vì các chỉ thị tương thích cả hai phạm vi. Nó chỉ chứng minh cú pháp/khả năng phân giải phụ thuộc, chưa chứng minh lịch thực chạy hoặc backup thành công. Cần password file hợp lệ, không tương tác.

Thử chạy service trực tiếp trên Ubuntu:

```bash
systemctl --user start backupctl.service
systemctl --user show backupctl.service -p Result -p ExecMainStatus
journalctl --user -u backupctl.service -n 30 --no-pager
```

Lệnh này không phải lần chạy do timer kích hoạt. Chỉ ghi nhận timer chạy thật khi quan sát lần trigger (kích hoạt), journal (nhật ký systemd) và snapshot mới của đúng tác vụ.

## Demo timer thật có khôi phục trạng thái ban đầu

Phần này **chỉ người dùng chủ động chạy** trên máy Ubuntu có unit đã cài. Nó gọi backup theo cấu hình service hiện tại; đọc `systemctl --user cat backupctl.service` trước để biết đúng kho/nguồn. Không dùng trong kiểm thử tự động. Ví dụ dùng drop-in (file ghi đè tạm thuộc tính unit) chỉ đổi lịch, giữ nguyên độ trễ vận hành; có thể cần đợi vài phút, không mặc định chắc chắn chạy trong 2 phút.

Lưu trạng thái, tạo lịch tạm và luôn hoàn tác khi khối lệnh kết thúc. Đoạn dưới chỉ hỗ trợ trạng thái ban đầu enabled/disabled và active/inactive; nếu unit masked hoặc đang lỗi, dừng để xử lý thay vì đoán trạng thái cần phục hồi.

```bash
(
  set -Eeuo pipefail
  unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  enabled_before=$(systemctl --user show backupctl.timer -p UnitFileState --value)
  active_before=$(systemctl --user show backupctl.timer -p ActiveState --value)
  [[ $enabled_before == enabled || $enabled_before == disabled ]]
  [[ $active_before == active || $active_before == inactive ]]
  timer_before=$(systemctl --user show backupctl.timer -p LastTriggerUSec --value)
  state_copy=$(mktemp -d /tmp/backupctl-timer-evidence.XXXXXX)
  systemctl --user cat backupctl.timer > "$state_copy/timer-before.txt"
  systemctl --user cat backupctl.service > "$state_copy/service-before.txt"
  bash backupctl.sh snapshots --json > "$state_copy/snapshots-before.json"
  dropin_dir="$unit_dir/backupctl.timer.d"
  mkdir -p "$dropin_dir"
  override_file=$(mktemp "$dropin_dir/90-demo-XXXXXX.conf")
  cleanup_timer_demo() {
    rc=$?
    trap - EXIT
    set +e
    rm -- "$override_file"
    systemctl --user daemon-reload
    if [[ $enabled_before == enabled ]]; then systemctl --user enable backupctl.timer
    else systemctl --user disable backupctl.timer; fi
    if [[ $active_before == active ]]; then systemctl --user restart backupctl.timer
    else systemctl --user stop backupctl.timer; fi
    bash backupctl.sh schedule status
    printf 'Bang chung timer: %s\n' "$state_copy"
    exit "$rc"
  }
  trap cleanup_timer_demo EXIT
  printf '[Timer]\nOnCalendar=\nOnCalendar=*:0/2\n' > "$override_file"
  systemctl --user daemon-reload
  systemctl --user start backupctl.timer
  systemctl --user list-timers backupctl.timer
  printf 'Cho timer trigger va backup ket thuc; giu nguyen do tre 5 phut.\n'
  read -r -p 'Nhan Enter sau khi da quan sat journal va snapshot moi: ' answer
  journalctl --user -u backupctl.service -n 50 --no-pager
  timer_after=$(systemctl --user show backupctl.timer -p LastTriggerUSec --value)
  [[ -n $timer_after && $timer_after != 0 && $timer_after != "$timer_before" ]]
  bash backupctl.sh snapshots --json > "$state_copy/snapshots-after.json"
  jq -n --slurpfile before "$state_copy/snapshots-before.json" \
    --slurpfile after "$state_copy/snapshots-after.json" \
    '[$after[0][] | select(.id as $id | all($before[0][]; .id != $id))]'
  systemctl --user show backupctl.service -p Result -p ExecMainStatus
)
```

Cần kiểm tra snapshot mới và journal khớp đúng lần trigger; nếu tác vụ khác cùng tạo snapshot, chỉ chênh lệch ID chưa đủ chứng minh quan hệ nhân quả. Khi khối lệnh thoát, chỉ drop-in của demo bị xóa, lịch gốc và trạng thái active/enable ban đầu được phục hồi. Kiểm tra lại `systemctl --user cat backupctl.timer` và `schedule status`. Nếu terminal bị kill cưỡng bức/mất điện khiến trap không chạy, xóa đúng file `90-demo-*.conf` vừa tạo sau khi xác định tên, daemon-reload và khôi phục trạng thái đã ghi. Không xóa drop-in khác của người dùng.

Nguồn: [systemd.timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html), [loginctl](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html), [systemctl](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html).
