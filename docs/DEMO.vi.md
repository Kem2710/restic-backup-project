# Kịch bản thuyết trình khoảng 10 phút

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

CLI là giao diện dòng lệnh. Snapshot là bản ghi dữ liệu tại một thời điểm; manifest là danh sách file kèm mã băm SHA-256 dùng để đối chiếu nội dung. Audit là nhật ký tác vụ có phạm vi; retention là chính sách giữ bản sao. Fixture là dữ liệu kiểm thử giả lập. Các lệnh dưới đây chỉ dùng thư mục mới trong `/tmp`, không sửa dữ liệu/cấu hình thật.

## Demo tự động và báo cáo

```bash
bash scripts/demo.sh
```

Script giữ kết quả trong thư mục đã in và tạo `DEMO-REPORT.md` tiếng Việt, gồm thời gian/môi trường, ID snapshot, từng bước PASS/FAIL, mã băm kỳ vọng/khôi phục, vị trí dữ liệu và phần chưa kiểm thử. Nếu bước lỗi, script trả mã lỗi và ghi FAIL. Không in hoặc đưa password vào báo cáo/Git; không cài/bật hoặc đổi timer thật.

Nghiệm thu toàn bộ:

```bash
bash scripts/verify.sh
```

Phần systemd trong bộ test dùng mô phỏng, không được nhận là timer kích hoạt thật. Các thao tác kho/khôi phục thành công vẫn dùng Restic thật. Báo cáo runtime (sinh lúc chạy) không được tự sao chép vào repository Git.

## 0:00–1:00 — Phạm vi và kiến trúc

Giới thiệu đề tài, một máy Ubuntu và kho local (hệ thống tập tin cục bộ). Restic cung cấp mã hóa, chống lưu trùng, snapshot và restore; nhóm tự viết Bash để quản lý cấu hình, validation (kiểm tra dữ liệu đầu vào), điều phối, khóa, audit, status và lịch. Mở README và `bash backupctl.sh help`. Không nhận thuật toán upstream (thành phần bên ngoài) là mã nhóm tự phát triển.

## 1:00–2:00 — Workspace và cấu hình riêng

Chạy từ thư mục project; hàm `democtl` chỉ đặt biến XDG cho tiến trình demo, không thay cấu hình hay biến HOME của tài khoản. Điểm mount là nơi ổ đã được gắn vào cây thư mục; demo này dùng `/tmp` nên không cần ổ ngoài. Chỉ chạy nếu dependency đã có; không tự sudo trong bài trình bày.

```bash
project_dir=$PWD
demo_dir=$(mktemp -d /tmp/backupctl-manual.XXXXXX)
mkdir -p "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/expected/v1" "$demo_dir/expected/v2"
democtl() {
  XDG_CONFIG_HOME="$demo_dir/xdg-config" XDG_STATE_HOME="$demo_dir/state" \
    bash "$project_dir/backupctl.sh" --config "$demo_dir/config.json" "$@"
}
printf 'Report version 1\n' > "$demo_dir/data/report.txt"
printf 'Recover this deleted file\n' > "$demo_dir/data/deleted.txt"
printf 'Temporary, excluded\n' > "$demo_dir/data/skip.tmp"
printf 'setting=initial\n' > "$demo_dir/sample config/app.conf"
cp -a "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/expected/v1/"
(cd "$demo_dir/expected/v1"; sha256sum data/report.txt data/deleted.txt 'sample config/app.conf') > "$demo_dir/expected-v1.sha256"
democtl configure \
  --source "$demo_dir/data" --source "$demo_dir/sample config" \
  --repository "$demo_dir/repository" --password-file "$demo_dir/secure/password" \
  --restore-dir "$demo_dir/restores" --exclude-file "$project_dir/config/excludes.txt" \
  --max-backup-age-hours 48
democtl config show
democtl init
```

Nhập kín mật khẩu và xác nhận khi init yêu cầu. Password nằm ngoài Git/nguồn; JSON chỉ chứa đường dẫn. Manifest phiên bản 1 nằm ngoài nguồn và không đổi sau khi sửa dữ liệu.

## 2:00–3:30 — Hai snapshot, sửa và xóa nhầm

```bash
democtl backup --json > "$demo_dir/backup-one.jsonl"
old_id=$(jq -er 'select(.message_type=="summary")|.snapshot_id' "$demo_dir/backup-one.jsonl")
printf 'Report version 2, changed\n' > "$demo_dir/data/report.txt"
rm -- "$demo_dir/data/deleted.txt"
printf 'setting=changed\n' > "$demo_dir/sample config/app.conf"
cp -a "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/expected/v2/"
(cd "$demo_dir/expected/v2"; sha256sum data/report.txt 'sample config/app.conf') > "$demo_dir/expected-v2.sha256"
democtl backup --json > "$demo_dir/backup-two.jsonl"
new_id=$(jq -er 'select(.message_type=="summary")|.snapshot_id' "$demo_dir/backup-two.jsonl")
printf 'Old: %s\nNew: %s\n' "$old_id" "$new_id"
democtl snapshots
democtl ls --snapshot "$old_id"
```

Chỉ xóa file giả do demo tạo. Cho thấy hai nguồn, một đường dẫn có dấu cách và `.tmp` bị loại. ID lấy từ đúng tóm tắt lần backup, không chọn nhầm bản cũ bằng vị trí trong danh sách.

## 3:30–5:30 — Khôi phục và đối chiếu

```bash
democtl restore --snapshot "$old_id" --target "$demo_dir/restore old"
democtl restore --snapshot latest --target "$demo_dir/restore latest"
(cd "$demo_dir/restore old$demo_dir"; sha256sum --check "$demo_dir/expected-v1.sha256")
(cd "$demo_dir/restore latest$demo_dir"; sha256sum --check "$demo_dir/expected-v2.sha256")
test -f "$demo_dir/restore old$demo_dir/data/deleted.txt"
test ! -e "$demo_dir/restore latest$demo_dir/data/deleted.txt"
democtl restore --snapshot "$new_id" --target "$demo_dir/selected config" --path "$demo_dir/sample config"
cmp "$demo_dir/expected/v2/sample config/app.conf" "$demo_dir/selected config$demo_dir/sample config/app.conf"
```

Mỗi lệnh `sha256sum --check` phải báo OK cho tất cả file; `test` và `cmp` thành công trả 0, không có nội dung là bình thường. Bản cũ đối chiếu manifest v1, bản mới đối chiếu v2, không so bản cũ với nguồn hiện tại đã bị sửa. Giải thích nguồn tuyệt đối `/tmp/.../data/report.txt` được tái tạo bên dưới đích, nên có phần đường dẫn `/tmp/...` sau `restore old`.

## 5:30–7:00 — Status và quá hạn có giải thích

```bash
status_rc=0
democtl status --json > "$demo_dir/status.json" || status_rc=$?
printf 'Status exit: %s\n' "$status_rc"
jq '{repository,latest_snapshot,latest_matching_snapshot,last_backup,last_full_backup,freshness,warnings}' "$demo_dir/status.json"
democtl status
```

`fresh` phải dựa trên audit đúng config/kho/host/tập nguồn và snapshot còn tồn tại. Exit 3 là `incomplete`, không thành công đầy đủ. Snapshot khác host/nguồn hoặc log cũ/mất bằng chứng phải là `unknown/unverified`. Không có systemd hoặc nguồn mất không cản hiển thị phần kho; mã 70 có thể báo lỗi truy vấn manager dù các phần khác vẫn có JSON hợp lệ. Đọc trường chi tiết, không bỏ qua lỗi Restic.

Mô phỏng quá hạn bằng **bản sao audit của demo**, không sửa đồng hồ hoặc log thật:

```bash
mkdir -p "$demo_dir/overdue-state/backupctl"
old_time=$(date --date='72 hours ago' --iso-8601=seconds)
jq -c --arg timestamp "$old_time" \
  'if .action=="backup" then .timestamp=$timestamp else . end' \
  "$demo_dir/state/backupctl/events.jsonl" > "$demo_dir/overdue-state/backupctl/events.jsonl"
overdue_rc=0
XDG_CONFIG_HOME="$demo_dir/xdg-config" XDG_STATE_HOME="$demo_dir/overdue-state" \
  bash "$project_dir/backupctl.sh" --config "$demo_dir/config.json" status --json \
  > "$demo_dir/status-overdue.json" || overdue_rc=$?
jq '{freshness,warnings}' "$demo_dir/status-overdue.json"
```

Nêu rõ đây là fixture lùi thời điểm kết thúc 72 giờ để kiểm tra cảnh báo `overdue` so với ngưỡng 48 giờ, không phải bằng chứng snapshot thật đã tồn tại 72 giờ. Mẫu test timestamp tương lai phải cho `unknown` và cảnh báo, không fresh. Menu mục 13 gọi status, mục 14 đổi ngưỡng.

## 7:00–8:00 — Log, retention và kiểm tra

```bash
democtl logs --lines 20
democtl retention --dry-run
democtl check --read-data
democtl stats
```

Chỉ ra timestamp (mốc thời gian), exit code, scope (phạm vi), snapshot ID. Retention nhóm toàn kho theo host + paths, các luật giữ kết hợp; preview không xóa gì. Check đọc dữ liệu thật; stats phân biệt byte logic với block filesystem cấp phát. Không dùng `--apply` ở kho cá nhân để thuyết trình.

## 8:00–10:00 — Systemd, bằng chứng và giới hạn

```bash
democtl schedule status
democtl schedule status --json
democtl schedule render --output "$demo_dir/systemd-preview"
cat "$demo_dir/systemd-preview/backupctl.timer"
```

Timer là đơn vị lịch, service là đơn vị chạy tác vụ. Service oneshot chạy xong trở về inactive là bình thường, không có nghĩa mất user manager. Timer thật là unit chung tài khoản, có thể không dùng cấu hình demo: không lấy success của service để kết luận dữ liệu demo đã backup. `render` kiểm tra file offline (không có manager), không cài/bật unit.

Bằng chứng người dùng đã báo: journal có `Starting → Backup successful → Finished` và snapshot mới; sau đó người dùng tắt timer, trả lịch 02:00. Kiểm thử tự động mô phỏng systemd là nguồn bằng chứng khác, không thay thế lịch thật. Muốn diễn tập trigger thực tế, thực hiện phần riêng có lưu/hoàn tác trạng thái trong [SYSTEMD.md](SYSTEMD.md); phần này có thể kéo dài hơn 10 phút vì giữ độ trễ vận hành.

Chốt giới hạn: máy tắt không chạy, lingering (giữ user manager sau đăng xuất) phải chủ động cấu hình khi cần, ổ ngoài phải mount sẵn. Bản sao cùng ổ không chống hỏng ổ; mất mật khẩu không giải mã được. File đang thay đổi không tạo trạng thái nhất quán của ứng dụng; database đang chạy ngoài phạm vi. Giữ kết quả ở `$demo_dir` để kiểm tra sau; không đưa dữ liệu/báo cáo riêng vào Git.
