# Checklist vận hành và trình diễn — Đợt 7

## 1. Mốc hiện có

Demo hiện có: `/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy`. Settings nằm trong `web-runtime/settings.json`; SQLite `web-runtime/auth.sqlite3` đã ở schema 6, quản trị viên `Vu` còn nguyên. Không cần `init-db`, migration, tạo demo hoặc tạo admin để triển khai service.

**Mốc nghiệm thu cuối 24/11/2026, 22:25:34 +07:** web và worker đã chạy bằng `backupctl-web.service` / `backupctl-worker.service`, đều enabled, active/running, đúng settings demo. Journal xác nhận khởi động lúc 21:48:49 sau reboot/đăng nhập, rồi restart lúc 21:59. `/healthz` trả HTTP 200, worker idle/heartbeat mới/giữ khóa, không có job queued/running khi kiểm tra. Không cần chạy lại bước chuyển từ terminal sang service trên máy đã nghiệm thu.

Đã đối chiếu backup/restore hai file bằng SHA-256, check metadata và retention preview thành công. Timer đã tạo snapshot `13f3dc8d` lúc 22:05 và `b3d4be0a` lúc 22:09 trong đúng kho demo. Trạng thái cuối **scope matched, lịch 02:00, timer disabled/inactive**; giữ bộ unit managed cho demo. [Bằng chứng chỉ đọc](test-output/stage7-live-acceptance.json), [báo cáo chi tiết và giới hạn](STAGE7-TEST-RESULTS.md), [timer và hoàn nguyên](TIMER-ACCEPTANCE.md).

Lượt [xem trước ban đầu](test-output/stage7-preflight.json) và các PID terminal ở báo cáo cũ là mốc lịch sử trước chuyển đổi. Không dùng chúng làm trạng thái hiện tại; kiểm tra lại service/heartbeat/scope trước mỗi buổi demo. `Linger=no`: đã xác minh sau đăng nhập, chưa nhận chạy khi chưa đăng nhập.

## 2. Trước buổi demo

- Máy bật, đúng tài khoản Ubuntu, nguồn và ổ chứa kho đã mount; đủ chỗ cho restore mới. Đồng hồ/múi giờ đúng.
- Chỉ một web ở `127.0.0.1:8000`, một worker cho runtime này. Không chạy terminal và service đồng thời. Kiểm tra `systemctl --user status`, `ss` và heartbeat trên giao diện; hướng dẫn lệnh trong [triển khai](DEPLOYMENT-SYSTEMD-USER.md).
- Đăng nhập `Vu` với tài khoản hiện có. Kiểm tra kho/nguồn và snapshot thật; không có số liệu dựng sẵn hoặc phần trăm giả.
- Không có job queued/running không rõ nguồn. Job interrupted phải được đối chiếu theo [WEB-JOBS.md](WEB-JOBS.md), [WEB-RESTORE.md](WEB-RESTORE.md), [WEB-MANAGEMENT.md](WEB-MANAGEMENT.md); không tự unlock hoặc gửi lại để làm mất dấu gián đoạn.
- Đối chiếu config/state/repository/hai nguồn demo, scope phải `matched`; kết thúc buổi nghiệm thu hiện có là 02:00, disabled/inactive. Nếu xuất hiện `unverified` hoặc `unreachable`, kiểm tra thay đổi unit/bus, không bật timer để thử vượt chặn.
- AI tạm hoãn nghiệm thu dịch vụ; không để phần trình diễn backup/restore/check phụ thuộc Gemini.
- Ghi nhận chính sách giữ bản sao và độ mới hiện tại nếu định trình diễn thay đổi; không thực hiện retention apply, prune hoặc xóa snapshot.

## 3. Sao lưu DB hiện có trước buổi demo

Lệnh quản trị sau dùng SQLite backup API để tạo bản nhất quán, từ chối ghi đè; không migration hoặc tạo lại DB. Ngừng gửi job và đợi các tác vụ kết thúc trước để mốc dễ đối chiếu. Backup và dữ liệu xác thực phải riêng tư, không đưa vào Git hoặc tài liệu nộp công khai.

```bash
PROJECT=/home/tranvanvu/restic-backup-project
DEMO=/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy
umask 077
mkdir -p "$HOME/.local/state/backupctl-stage7-demo"
EVIDENCE=$(mktemp -d "$HOME/.local/state/backupctl-stage7-demo/demo.XXXXXX")
cp -p -- "$DEMO/web-runtime/settings.json" "$EVIDENCE/settings-before.json"
env -i HOME="$HOME" USER="$USER" PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 \
  PYTHONPATH="$PROJECT/web" BACKUPWEB_SETTINGS="$DEMO/web-runtime/settings.json" \
  "$PROJECT/web/.venv/bin/python" -m app.manage backup-db --output "$EVIDENCE/auth-before.sqlite3"
```

Ghi lại đường dẫn `$EVIDENCE` để giữ đúng bản sao và log của buổi demo. Không phục hồi DB chỉ để xóa lịch sử demo. Nếu thật sự cần khôi phục DB do sự cố, dừng đúng web/worker, giữ bản DB lỗi để đối chiếu và dùng quy trình khôi phục DB đã nêu trong [WEB-JOBS.md](WEB-JOBS.md). Bản sao DB không khôi phục snapshot, unit hoặc config trên đĩa; phải đối chiếu các thành phần đó riêng.

## 4. Tạm hoãn AI và quyền demo

**Nghiệm thu phân tích AI thật thành công còn chờ — successful live AI acceptance pending.** Analysis `8028e791-8e64-41d9-8880-a6dfcc79ce1f` đã lưu `failed / provider_unavailable`; bằng chứng HTTP 503 thuộc lượt trước, không phải kết quả gọi mới trong Đợt 7. Không có yêu cầu Gemini thật nào do công việc Đợt 7 gửi đi. Không thay bằng dịch vụ giả trong hệ thống đang sử dụng, không sửa model/key/schema/lịch sử AI.

Muốn chủ động tắt quyền AI trong buổi demo: đợi lượt AI đang chạy kết thúc, lưu bản settings riêng tư như trên; mở file bằng trình soạn thảo cục bộ, chỉ đổi `"allow_ai_analysis": false`, giữ đúng JSON và quyền 600. Restart **web** để đọc settings mới; worker không thực thi AI nên không cần restart vì trường này. Không thay hoặc xóa `ai_key_file`, model hay lịch sử. Sau demo, đổi riêng trường đó về giá trị đã ghi nhận trước demo, đợi yêu cầu hiện tại kết thúc rồi restart web. Không ghi đè cả settings cũ nếu trong buổi demo đã có thay đổi hợp lệ khác. Không đặt biến môi trường để ghi đè quyền: unit chỉ đọc nguồn settings đã chỉ định.

Đợt 7 không thêm trường settings hay tự bật quyền. Các quyền hiện có mặc định đều `false`: `allow_backup_jobs`, `allow_restore_jobs`, `allow_policy_changes`, `allow_schedule_control`, `allow_maintenance_jobs`, `allow_ai_analysis`. Chỉ người vận hành sửa trường cần dùng trong file settings và restart tiến trình liên quan khi không có job đang chạy. Giữ các quyền đang sử dụng theo lựa chọn hiện tại; không chạy kịch bản bật toàn bộ quyền cho tiện demo.

## 5. Nghiệm thu thủ công sau khi chuyển sang service

Các bước sau là quy trình cho lần triển khai/demo tiếp theo. Máy hiện đã đạt các bằng chứng ở mục 1; không cần gửi job, reboot, đổi lịch hay chạy lại backup chỉ để cập nhật tài liệu.

1. Theo đúng [quy trình chuyển đổi](DEPLOYMENT-SYSTEMD-USER.md): chờ job xong → dừng đúng terminal web/worker → preview xác nhận cổng/khóa trống → install → start → kiểm tra HTTP và heartbeat → mới enable nếu muốn.
2. Kiểm tra đăng nhập, Tổng quan, Snapshot, Nhật ký và Lịch sao lưu. Worker vắng mặt phải thể hiện chưa sẵn sàng; không chỉ nhìn service active.
3. Nếu chủ động demo backup, xác nhận một job qua web, ghi ID, chờ kết quả. Đối chiếu audit và snapshot ID trong đúng kho. Không gọi AI. Restart riêng web khi job worker đang xử lý có thể kiểm chứng tính độc lập, nhưng chỉ chọn dữ liệu demo và ghi rõ đây là một lần thử có chủ đích.
4. Duyệt snapshot, chọn một file demo, restore vào thư mục mới do ứng dụng tạo. Đối chiếu nội dung/checksum với dữ liệu demo, không ghi đè nguồn. Thư mục restore nằm trong runtime dữ liệu demo riêng, không phải thư mục unit.
5. Xác nhận check trên đúng kho, chờ worker kết thúc và đối chiếu kết quả. Retention chỉ dùng xem trước, không apply. Backup/restore/check hoạt động khi quyền AI tắt.
6. Kiểm tra dừng/restart worker bằng một lần thử riêng nếu cần. Dừng khi có job có thể dẫn tới interrupted; restart không tự retry, không tự unlock. Đối chiếu audit và dùng quy trình review hiện có; không chỉnh DB để làm test đạt. Các thử nghiệm gián đoạn tự động đã dùng runtime riêng; không bắt buộc gây gián đoạn dữ liệu demo đang dùng để hoàn thành việc chuẩn bị Đợt 7.
7. Thử timer thật chỉ theo [checklist timer](TIMER-ACCEPTANCE.md), khi chủ động cho phép tạo snapshot thật. Không cộng kết quả mock vào bằng chứng timer thật.
8. Đã có bằng chứng reboot/đăng nhập ngày 24/11: boot hiện tại bắt đầu 21:47:55, user manager từ 21:48:48, hai unit Started lúc 21:48:49 và worker sẵn sàng ngay sau đó. Nếu kiểm tra lại ở lần sau, ghi boot ID và trạng thái ban đầu; không suy ra hoạt động không đăng nhập khi Linger vẫn no.

## 6. Lưu bằng chứng và trả trạng thái sau demo

Ghi ID job, snapshot ID, config/kho đúng phạm vi, thời điểm, mã thoát, kết quả kiểm tra nội dung restore và giới hạn của lần thử. Chụp màn hình giao diện sau khi đã che đường dẫn riêng nếu dùng trong báo cáo công khai. Không dùng ảnh giả làm bằng chứng. Lần cập nhật chỉ đọc này không tạo ảnh browser mới; journal/audit/snapshot/hash là bằng chứng đã đối chiếu.

```bash
journalctl --user -u backupctl-web.service -u backupctl-worker.service -b --no-pager \
  > "$EVIDENCE/console-journal.log"
systemctl --user show backupctl-web.service backupctl-worker.service --no-pager \
  -p ActiveState,SubState,UnitFileState,MainPID,ExecMainStatus \
  > "$EVIDENCE/console-services.properties"
```

Trả lịch/timer theo bản gốc và trạng thái đã ghi, không đoán theo tài liệu; nếu giữ unit cũ khác config thì cảnh báo scope trên web là đúng. Nếu đã trình diễn đổi chính sách, dùng trang Chính sách xem trước và gửi job trả **các giá trị ban đầu đã ghi**, đối chiếu job/audit và config hiện tại. Không thay cả file config để bỏ qua khóa/fingerprint. Không cần đổi chính sách khi chỉ nghiệm thu backup/restore/check.

Trả `allow_ai_analysis` về giá trị trước demo nếu đã chủ động tắt. Chọn giữ service hay trở lại terminal theo [gỡ/hoàn nguyên unit](DEPLOYMENT-SYSTEMD-USER.md); không chạy đồng thời hai cách. Giữ snapshot, restore và bằng chứng demo; không tự xóa dữ liệu để làm sạch báo cáo.

## 7. Kết quả đã đạt và giới hạn còn lại

- Đã đạt: hai user service sau reboot/đăng nhập; backup; hai restore file trùng SHA-256 snapshot; check metadata; retention preview; hai backup trong phiên timer thật; lịch cuối 02:00, disabled/inactive, matched. Bằng chứng từ máy đã được đối chiếu, không chỉ dựa lịch sử chat.
- File đánh dấu Đợt 7 ở nguồn hiện đã thay đổi; file restore khớp **phiên bản snapshot**, không khớp nguồn hiện tại. Khi trình diễn khôi phục phiên bản cũ phải dùng snapshot làm chuẩn, không sửa file nguồn để làm hash trùng.
- Chưa nhận là đã kiểm chứng: chạy không đăng nhập/lingering, crash cưỡng bức khi service thật đang ghi, check đọc mọi byte kho hoặc khôi phục toàn bộ hệ thống. Các ca tự động mô phỏng/tiến trình riêng không thay những bằng chứng này.
- Kết quả tự động 310 ca web và 46 nhóm Bash thuộc lượt trước; lần cập nhật chỉ đọc này không chạy lại test, không tạo ảnh browser mới. Xem [báo cáo Đợt 7](STAGE7-TEST-RESULTS.md).
- AI thật thành công vẫn chờ; không nằm trong điều kiện nghiệm thu vận hành Linux Đợt 7.
