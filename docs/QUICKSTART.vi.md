# Bắt đầu nhanh trên Ubuntu

Các thuật ngữ dùng trong hướng dẫn: CLI là giao diện dòng lệnh; backup là sao lưu, restore là khôi phục; snapshot là bản ghi dữ liệu tại một thời điểm; retention là chính sách giữ bản sao; log/audit là nhật ký tác vụ; metadata là dữ liệu quản trị; state là thư mục chứa trạng thái, log và cache (bộ nhớ đệm). JSON là định dạng dữ liệu có cấu trúc; stdout/stderr lần lượt là luồng đầu ra và luồng lỗi. Host/hostname là tên máy; mount là gắn filesystem vào cây thư mục; user manager là trình quản lý systemd của tài khoản. SHA-256 là thuật toán băm để đối chiếu nội dung file, không phải cách mã hóa mật khẩu.

Chạy bằng tài khoản thường trong thư mục project. Không chạy toàn bộ ứng dụng bằng sudo. Các thư mục dữ liệu dưới đây là dữ liệu mẫu mới; nếu đã có dữ liệu trùng tên, hãy đổi tên thư mục trước khi chạy phần tạo mẫu.

## 1. Cài công cụ và kiểm tra

```bash
cd /home/tranvanvu/restic-backup-project
bash scripts/install-deps.sh
bash backupctl.sh doctor
```

Script cài đặt gọi apt qua sudo khi **bạn chủ động chạy**. `doctor` không cài hay thay đổi hệ thống; nó in phiên bản công cụ, dependency thiếu và trạng thái user manager của systemd. Trên máy khác, thay lệnh `cd` bằng đường dẫn project thực tế.

## 2. Tạo dữ liệu mẫu và cấu hình

```bash
mkdir -p "$HOME/backupctl-data" "$HOME/backupctl-sample-config"
printf 'Bao cao phien ban 1\n' > "$HOME/backupctl-data/report.txt"
printf 'setting=yes\n' > "$HOME/backupctl-sample-config/app.conf"
printf 'Khong sao luu file tam\n' > "$HOME/backupctl-data/skip.tmp"

bash backupctl.sh configure \
  --source "$HOME/backupctl-data" \
  --source "$HOME/backupctl-sample-config" \
  --repository "$HOME/backupctl-storage/repository" \
  --password-file "$HOME/.config/backupctl/password" \
  --restore-dir "$HOME/backupctl-restores" \
  --exclude-file "$PWD/config/excludes.txt" \
  --keep-last 7 --keep-daily 7 --keep-weekly 4 --keep-monthly 6

bash backupctl.sh config show
bash backupctl.sh config validate
```

Đường dẫn phải tuyệt đối và được đặt trong dấu nháy khi có dấu cách. Cấu hình JSON được đọc bằng jq, không được thực thi. Khi cập nhật, trường không chỉ định được giữ nguyên; nếu có `--source`, hãy truyền lại **toàn bộ** nguồn cần lưu. Chặn nguồn trùng/chồng lấn kho, password, config, log hoặc nơi restore. Không chọn cả `$HOME` nếu các thành phần này cũng nằm trong `$HOME`.

Mẫu sửa tay: `config/example.json`; thay tất cả giá trị mẫu chờ thay rồi nhập bằng `configure --from /duong/dan/tuyet/doi.json`. Không đưa cấu hình thật hoặc password vào Git. Để dùng ổ ngoài đã mount, thay hai đường dẫn sau cho đúng máy:

```bash
bash backupctl.sh configure \
  --repository "/media/$USER/BackupDisk/restic-repo" \
  --mountpoint "/media/$USER/BackupDisk"
```

Nếu ổ chưa mount, ứng dụng từ chối truy cập kho. Muốn quay lại kho local, truyền lại `--repository` và `--mountpoint none`.

## 3. Khởi tạo và sao lưu hai lần

```bash
bash backupctl.sh init
# Nhập kín mật khẩu hai lần. Giữ một bản mật khẩu ở nơi an toàn riêng biệt.
bash backupctl.sh backup
bash backupctl.sh snapshots

printf 'Bao cao phien ban 2 da sua\n' > "$HOME/backupctl-data/report.txt"
bash backupctl.sh backup
bash backupctl.sh snapshots --json
bash backupctl.sh ls --snapshot latest
```

`init` tạo password file quyền 600 bên ngoài project nếu chưa tồn tại. Nếu kho đã có, chỉ kiểm tra và giữ nguyên. `backup` không tự init, không tự unlock. Mã 0 là đầy đủ; mã 3 là snapshot **không đầy đủ**, cần kiểm tra quyền đọc/file đang thay đổi. Các mã khác là lỗi; kiểm tra bằng `echo $?` ngay sau lệnh. stdout JSON có thể đưa cho giao diện tương lai, còn thông báo lỗi ở stderr.

## 4. Khôi phục và đối chiếu

Lệnh đầu tự tạo thư mục đích mới dưới `restore_dir` và in đường dẫn. Lệnh sau dùng đích riêng; nếu chạy lại, đổi tên hoặc chọn một thư mục trống mới.

```bash
bash backupctl.sh restore --snapshot latest
bash backupctl.sh restore --snapshot latest --target "$HOME/recovery-review-1"
sha256sum \
  "$HOME/backupctl-data/report.txt" \
  "$HOME/recovery-review-1$HOME/backupctl-data/report.txt"

bash backupctl.sh restore --snapshot latest \
  --target "$HOME/recovery-single-1" \
  --path "$HOME/backupctl-data/report.txt"
```

Hai SHA-256 phải giống nhau nếu nguồn chưa thay đổi sau backup. Với nguồn `/home/user/backupctl-data/report.txt` và đích `/home/user/recovery-review-1`, file nằm tại `/home/user/recovery-review-1/home/user/backupctl-data/report.txt`. Đây là cấu trúc đường dẫn tuyệt đối trong snapshot được tái tạo bên dưới đích. Khôi phục một file vẫn giữ cấu trúc này.

Để chọn snapshot cũ chính xác, lấy ID từ `snapshots` hoặc dùng các lệnh sau (cấu hình ví dụ mặc định):

```bash
config_path="${XDG_CONFIG_HOME:-$HOME/.config}/backupctl/config.json"
old_id=$(bash backupctl.sh --config "$config_path" snapshots --json | jq -r 'sort_by(.time) | first | .id')
bash backupctl.sh restore --snapshot "$old_id" --target "$HOME/recovery-old-1"
```

CLI kiểm tra snapshot, file chọn và đích trước khi tạo thư mục. Đích mới/trống phải tách nguồn, kho, metadata và thư mục hệ thống. Nguồn đã bị xóa vẫn có thể khôi phục snapshot cũ. `latest` là snapshot mới nhất toàn kho. Không có lựa chọn ghi đè trực tiếp dữ liệu nguồn; hãy xem và so sánh trước khi chép dữ liệu về.

## 5. Retention, check, stats, log và menu

```bash
bash backupctl.sh retention --dry-run
bash backupctl.sh check
bash backupctl.sh check --read-data
bash backupctl.sh stats
bash backupctl.sh stats --mode raw-data --json
bash backupctl.sh logs --lines 20
bash backupctl.sh menu
```

Retention mặc định chỉ xem trước. Chỉ khi đã đọc đúng danh sách giữ/xóa mới chủ động chạy `bash backupctl.sh retention --apply`. Lệnh này forget/prune thật. Chính sách áp dụng riêng cho **mỗi nhóm host + bộ đường dẫn nguồn trong toàn kho**; đổi nguồn hoặc host tạo nhóm khác. Các luật giữ kết hợp nhau; `keep-last 1` không có nghĩa toàn kho chắc chắn chỉ còn một snapshot. Backup và timer không tự dọn snapshot.

`stats` ghi rõ đơn vị byte. `restore-size` là kích thước dữ liệu logic qua các snapshot, `raw-data` là số liệu blob của Restic, còn `repository_allocated_bytes` là số byte block filesystem mà `du` báo. Không coi ba số này là một.

## 6. Lịch tự động (bạn chủ động bật khi cần)

```bash
bash backupctl.sh schedule install
bash backupctl.sh schedule set-calendar --calendar '*-*-* 03:30:00'
bash backupctl.sh schedule enable
bash backupctl.sh schedule status
systemctl --user list-timers backupctl.timer
journalctl --user -u backupctl.service -n 30 --no-pager
bash backupctl.sh schedule disable
```

Mặc định bàn giao là 02:00 mỗi ngày theo múi giờ máy, độ trễ ngẫu nhiên tối đa 5 phút. `schedule install` không tự bật. Lịch sai được từ chối trước khi thay file cũ. Cần user manager của systemd; môi trường container có thể chỉ kiểm tra file khi không có manager được. Muốn chạy sau logout và từ boot, đọc [SYSTEMD.md](SYSTEMD.md) về `loginctl enable-linger`. Máy tắt thì **không có tác vụ chạy**; `Persistent=true` có thể chạy bù một lần khi manager hoạt động lại.

## 7. Demo và kiểm thử

```bash
bash scripts/demo.sh
bash scripts/verify.sh
```

Demo dùng dữ liệu giả trong `/tmp`, tự tạo hai snapshot, sửa/xóa file mẫu, restore cũ/latest/chọn thư mục, đối chiếu SHA-256, xem retention, check, stats, log và timer. Demo không cài/bật timer và giữ lại kết quả để xem. `/tmp` không phải nơi lưu bản sao lâu dài. Xem [kịch bản thuyết trình](DEMO.vi.md) và [bảng kiểm thử](TEST-RESULTS.md).

Bản sao cùng ổ không bảo vệ khi ổ hỏng; mất mật khẩu thì không thể khôi phục. File đang thay đổi không bảo đảm trạng thái nhất quán của ứng dụng. Phiên bản này không sao lưu trực tiếp cơ sở dữ liệu đang chạy.


## 8. Status tổng hợp và ngưỡng quá hạn

```bash
bash backupctl.sh status
bash backupctl.sh status --json
bash backupctl.sh configure --max-backup-age-hours 48
bash backupctl.sh schedule status --json
```

Status không sao lưu, không init/unlock, không sửa cấu hình, không ghi audit, không bật timer. Nguồn bị xóa, kho chưa init hoặc systemd thiếu vẫn hiển thị các phần còn đọc được. Thiếu cấu hình hợp lệ hoặc công cụ JSON cần thiết vẫn là lỗi đầu vào.

Mặc định 48 giờ, hỗ trợ cấu hình cũ thiếu `max_backup_age_hours`. Chỉ chấp nhận số nguyên dương. `fresh` nghĩa có backup đầy đủ đúng phạm vi chưa quá ngưỡng; `overdue` là đã quá ngưỡng; `never-backed-up` là chưa có bằng chứng/bản sao đúng phạm vi ở kho hiện tại; `unknown` là chưa đủ bằng chứng hoặc timestamp (mốc thời gian) bất thường. Audit mới gắn config/kho/host/tập nguồn và ID snapshot; exit 3 là `incomplete` (không đầy đủ), không tính thành công đầy đủ. Log cũ, log bị xoay mất hoặc snapshot ngoài ứng dụng không được đoán là success. Snapshot host/bộ nguồn khác không chứng minh cấu hình đang xem đã được sao lưu.

Status trả 0 khi chỉ có cảnh báo vận hành, trả 70 khi có lỗi truy vấn thật nhưng vẫn xuất JSON từng phần. Xem `query_exit_code`, `repository.exit_code`, `freshness` và `warnings`. `schedule status` không cần cấu hình backup và trả 0 kể cả disabled/inactive hoặc service failed; không có systemctl trả 69, lỗi kết nối/truy vấn trả 70. Service chạy xong về inactive là bình thường. Timestamp rỗng/0 hiển thị chưa có, không suy ra ngày giả.

Nếu kho đã có snapshot nhưng audit cũ không đủ phạm vi thì `unknown/unverified` là kết quả đúng. Một lần backup đầy đủ bằng bản CLI mới sẽ ghi bằng chứng mới; chỉ chạy khi bạn muốn tạo snapshot, không có tự động sửa cảnh báo. Menu mục 13 xem status, mục 14 đổi ngưỡng.

Demo mới tạo `DEMO-REPORT.md` tiếng Việt dưới thư mục `/tmp/backupctl-demo.XXXXXX`, ghi ID snapshot, từng bước, mã băm kỳ vọng/khôi phục và phần chưa kiểm thử. Mô phỏng quá hạn dùng bản sao audit trong state riêng, không sửa đồng hồ hoặc log thật. Xem từng lệnh thuyết trình ở [DEMO.vi.md](DEMO.vi.md), hướng dẫn timer thật có hoàn tác ở [SYSTEMD.md](SYSTEMD.md).
