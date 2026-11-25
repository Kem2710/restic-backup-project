# Kết quả kiểm thử thực tế và nguồn bằng chứng

Bổ sung ngày **24/11/2026**: đã giữ và chạy lại đủ 46 nhóm Bash trước/sau khi thêm backend chỉ đọc, đều đạt; backend có 34 ca đạt, tách fake CLI, Restic thật và HTTP loopback thật. Chi tiết hiện trạng, thay đổi audit của lệnh snapshots, môi trường, kết quả và giới hạn đợt 1 nằm trong [WEB-TEST-RESULTS.md](WEB-TEST-RESULTS.md); cách chạy ở [web/README.md](../web/README.md). Phần bên dưới ghi bằng chứng lịch sử ngày 17/11, không phải tuyên bố có thêm lần kích hoạt timer thật ở đợt web.

Ngày: **17/11/2026**, múi giờ Asia/Ho_Chi_Minh. Tài liệu phân biệt kiểm thử tích hợp (phối hợp các thành phần bằng thao tác thật), mô phỏng (mock) systemd, truy vấn chỉ đọc trên máy hiện tại và bằng chứng người dùng đã cung cấp. Không coi kiểm tra cú pháp là timer đã chạy.

## Môi trường và cách chạy lại

Ubuntu 26.04.1 LTS amd64; tài khoản thường UID 1000; Bash 5.3.9; Restic **0.18.1** (gói 0.18.1-3ubuntu1, Go 1.25.0); jq 1.8.1; ShellCheck 0.11.0; util-linux 2.41.3; systemd-analyze 259. Snapshot là bản ghi dữ liệu tại một thời điểm; audit là nhật ký có thể đối chiếu tác vụ; fixture là dữ liệu giả lập riêng để kiểm tra một tình huống; JSON Lines là mỗi dòng một đối tượng JSON.

```bash
bash scripts/verify.sh
bash scripts/demo.sh
```

Ở đợt xây dựng ban đầu, Restic/ShellCheck được tải bằng `apt-get download` và giải nén trong `/tmp/backupctl-tools/root`; không cài sudo. Câu lệnh bằng chứng của đợt đó được giữ nguyên:

```bash
PATH=/tmp/backupctl-tools/root/usr/bin:$PATH bash scripts/verify.sh
```

Đợt bổ sung dùng Restic và ShellCheck đã có trong `/usr/bin`, không tự cài thêm dependency (công cụ phụ thuộc). Toàn bộ kho và dữ liệu thử trong thư mục tạm mới. Sandbox (môi trường hạn chế quyền) gây `lchown ... invalid argument` khi restore metadata (dữ liệu quản trị) của `/tmp`; các lần kiểm tra restore thành công chạy ngoài hạn chế filesystem đó, vẫn bằng tài khoản thường và dữ liệu giả, không bỏ guard (điều kiện chặn thao tác không an toàn).

## Nghiệm thu cuối bản bổ sung

Đã chạy `bash scripts/verify.sh` thành công, mã thoát 0, không bỏ qua nhóm nào trên tài khoản thường:

```text
bash -n: PASS (15 files)
ShellCheck: PASS
# PASS: 27 integration groups
# PASS: 17 status groups (systemd mocked; repository operations use real Restic)
# PASS: 2 demo groups; timer behavior mocked, repository/recovery in success run uses real Restic
```

Tổng cộng **46 nhóm**. Nhóm log lớn có fixture JSON Lines vượt 128 KiB để kiểm tra không phụ thuộc giới hạn độ dài một đối số hệ điều hành. Kiểm tra tài liệu bổ sung: cả **6 file Markdown** dùng tiếng Việt, giữ nguyên khối Bash và liên kết cũ; **37 khối lệnh Bash** qua `bash -n`, liên kết nội bộ trỏ tới file tồn tại. Chú thích/thông báo tiếng Anh nằm trong mã/bằng chứng được giữ nguyên theo yêu cầu.

## Phần CLI cũ được giữ lại

Đợt đầu in nguyên văn **`# PASS: 27 integration groups`**, `bash -n` đạt 11 file Bash và ShellCheck không có chẩn đoán. Bộ kiểm thử gốc được giữ, tiếp tục chạy trong nghiệm thu bản mới.

| Nhóm hành vi | Kết quả đã quan sát |
|---|---|
| Cấu hình JSON, nhiều nguồn có dấu cách | PASS, kiểm tra hợp lệ và quyền 600 |
| Backup trước init | PASS, mã 10, không tự tạo kho |
| Init hai lần và init sau khi có snapshot | PASS, SHA-256 cấu hình kho và snapshot giữ nguyên |
| Backup nhiều nguồn, loại trừ | PASS, đủ hai nguồn; không có `skip.tmp` |
| Hai phiên bản nguồn | PASS, số snapshot từ 1 thành 2 |
| Restore cũ và latest | PASS, SHA-256 khớp đúng phiên bản kỳ vọng |
| Restore chọn file/thư mục, tên có `[]*?` | PASS, chỉ dữ liệu chọn được khôi phục, ký tự đại diện được vô hiệu hóa |
| Đích mặc định | PASS, tạo thư mục mới duy nhất |
| Cập nhật sai | PASS, SHA-256 config cũ giữ nguyên; chặn nguồn thiếu/bao nhau, kho chồng nguồn qua symlink (liên kết tượng trưng), retention rỗng/âm/phân số, đường dẫn tương đối và trường lạ |
| Mật khẩu | PASS, chặn trong project/Git/state và quyền 644 |
| Chuỗi shell trong JSON | PASS, không thực thi lệnh, dữ liệu bị kiểm tra như đường dẫn |
| Tham số CLI sai | PASS, mã 64 |
| Restore nguy hiểm | PASS, chặn nguồn/kho/thư mục cha/hệ thống, symlink vào nguồn, đích có file ẩn |
| Snapshot hoặc mục chọn không tồn tại | PASS, mã 65 trước khi tạo đích |
| Nguồn đã mất/đổi cấu hình nguồn | PASS, backup bị từ chối nhưng restore vẫn được; nguồn của snapshot cũ vẫn được bảo vệ |
| Sai password | PASS, mã Restic 12 giữ nguyên, không reinit |
| Chạy chồng | PASS, flock trả 75 cả với hai config khác nhau của một kho |
| Điểm mount không sẵn sàng | PASS, init/backup bị từ chối, không ghi kho xuống ổ nền |
| Init thư mục lạ không rỗng | PASS, từ chối và giữ file đánh dấu |
| File không đọc được, quyền 000 | PASS, Restic trả 3, audit `incomplete`, không báo đầy đủ |
| Retention xem trước và áp dụng | PASS, dry-run giữ số snapshot; `--apply` forget/prune thật chỉ trong kho tạm |
| Check và stats | PASS, kiểm tra metadata/toàn bộ dữ liệu; thống kê tách byte logic/blob/block cấp phát |
| Audit, xoay log | PASS, JSON hợp lệ, không có mật khẩu thử, lỗi không thành success; ngưỡng 1 MiB được kiểm tra |
| Unit/lịch | PASS, kiểm tra file bằng systemd-analyze; lịch sai giữ SHA-256 file cũ; service chỉ backup |
| Nhập password qua terminal giả lập PTY ở đợt đầu | PASS, không hiện ký tự; xác nhận khác trả 65 và không tạo kho; trùng tạo file quyền 600 |

## Phần status và demo bổ sung

Các kết quả mới được ghi theo nhóm; mỗi nhóm có nhiều phép khẳng định. Thao tác kho dùng Restic thật; trạng thái systemd trong test dùng executable chỉ dành cho fixture, không quản lý manager thật.

| Hành vi | Kết quả/điều kiện |
|---|---|
| Status chữ và JSON trước init | PASS, có từng thành phần, không tạo kho |
| Cấu hình cũ thiếu `max_backup_age_hours` | PASS, đọc mặc định 48; giá trị 0/âm/phân số bị từ chối, không thay config |
| Backup đầy đủ đúng phạm vi | PASS, `fresh` chỉ với audit và snapshot tương ứng |
| Quá hạn và timestamp tương lai | PASS với bản sao audit riêng, không đổi đồng hồ/log thật |
| Log cũ không scope | PASS, vẫn đọc được nhưng không chứng minh đầy đủ |
| Sai kho/config/host/tập nguồn hoặc ID không còn | PASS, không dùng làm bằng chứng |
| Log xoay hoặc mất/lỗi định dạng | PASS, đọc `.1`..`.3`, thiếu bằng chứng không fresh |
| Snapshot toàn kho và đúng tập nguồn | PASS, tách hai trường; không lệ thuộc thứ tự nguồn; so mốc thời gian thật khi host dùng UTC khác nhau |
| Backup exit 3 | PASS với file không đọc được thật, `incomplete` không tạo bằng chứng đầy đủ |
| Nguồn mất, kể cả chứa file excludes | PASS, status/restore vẫn dùng được; backup/config validate vẫn kiểm tra nguồn/excludes |
| Các trạng thái systemd | PASS bằng mock: chưa cài, disabled/inactive, enabled/waiting, không có timestamp lần chạy, đang chạy, inactive sau success, failed |
| Lỗi kết nối/truy vấn | PASS, trả 70, stdout JSON hợp lệ, vẫn có phần kho |
| Sai password khi status | PASS bằng Restic thật, mã thành phần 12, trạng thái unknown |
| Không có systemctl | PASS, cảnh báo và vẫn đọc kho, không biến thành lỗi toàn bộ báo cáo |
| Snapshot có thời gian tương lai | PASS bằng Restic thật với `--time`, không phân loại fresh |
| Status không làm thay đổi kho/config/audit | PASS, đối chiếu snapshot/config hash và log ngay trước/sau status |
| Demo hai phiên bản và báo cáo | PASS, manifest (danh sách file và SHA-256) riêng cho từng phiên bản, file xóa nhầm chỉ còn ở bản cũ, đối chiếu cấu hình chọn riêng |
| Demo lỗi | PASS bằng lỗi init giả lập, báo cáo FAIL và giữ exit 42, không ghi kết quả cuối PASS |

## Bằng chứng systemd trên máy người dùng

**Nguồn do người dùng cung cấp:** trước lần sửa này, timer đã thực sự kích hoạt service và tạo snapshot; người dùng mô tả journal có **`Starting → Backup successful → Finished`**. Sau đó đã disable timer và trả lịch 02:00. Đây là bằng chứng được cung cấp, không phải một lần Codex tự kích hoạt/quan sát lại trong đợt bổ sung; chưa gắn thêm timestamp/ID hoặc trích journal không được cung cấp.

**Truy vấn chỉ đọc thực tế của Codex ở đợt bổ sung:** manager truy cập được ngoài sandbox; timer `loaded`, `UnitFileState=disabled`, `ActiveState=inactive`, `SubState=dead`, lịch `02:00`. Service `inactive`, `Result=success`, `ExecMainStatus=0`, nhưng timestamp start/exit rỗng. CLI mới `schedule status --json` trả 0; mốc rỗng trả null, không có ngày giả. Timestamp đã mất không phủ nhận bằng chứng lịch sử người dùng, nhưng cũng không được dùng để tự khẳng định một lần chạy mới.

Status tổng hợp đọc được kho đang dùng, trả 0 và `unknown` vì audit cũ thiếu scope. Kết quả này không nói backup cũ thất bại, chỉ không đủ bằng chứng định danh để tính độ mới. Không chạy backup mới trên kho thật để làm status thành fresh. Timer/lịch giữ nguyên, không cài hoặc bật trong quá trình phát triển.

## Giới hạn kiểm chứng

- Chưa có lần Codex tự kích hoạt timer thật ở bản mới. Mock systemd và kiểm tra file offline (không có manager hoạt động) không được tính là lịch chạy thật.
- Trình apt được kiểm tra cú pháp/đọc mã, không chạy sudo ở đợt này.
- Kiểm tra điểm mount thiếu đã có; chưa thử ổ ngoài thật, ngắt ổ, UUID, mất điện, logout/boot/lingering (giữ user manager sau đăng xuất) hoặc đánh thức máy.
- Chỉ chạy đầy đủ với Restic 0.18.1; các bản khác chưa có ma trận kiểm thử riêng.
- Chưa kiểm tra toàn diện ACL (danh sách quyền truy cập), xattr (thuộc tính mở rộng), tính di động ownership (chủ sở hữu), đối thủ thay filesystem đồng thời. Audit không chống chính người dùng cố tình sửa.
- Không dùng dữ liệu cá nhân, kho production (đang sử dụng thật) hoặc database đang chạy để thử thao tác ghi/xóa. Truy vấn trạng thái thật chỉ đọc, ngoài cache/khóa đọc thông thường mà Restic có thể tạo.
- `git status --short` trong workspace này báo `fatal: not a git repository (or any of the parent directories): .git`; `.git` hiển thị là thư mục placeholder chỉ đọc. Không khởi tạo/ghi Git thay người dùng. Đã lưu bản đối chiếu các file ban đầu trong `/tmp` trước khi sửa.

## Cách hiểu kết quả và báo cáo

Mã 0 của status nghĩa truy vấn/lập báo cáo được, không hứa backup còn mới. Đọc `freshness`, `warnings` và từng thành phần. Mã 70 nghĩa lỗi truy vấn thật, vẫn có JSON các phần khác. Cấu hình/đầu vào sai dùng 64/65, thiếu dependency bắt buộc dùng 69. `incomplete`, `overdue`, `unknown` là trạng thái dữ liệu/cảnh báo, không được đổi thành success đầy đủ.

Mỗi lần `scripts/demo.sh` in đường dẫn báo cáo `DEMO-REPORT.md` dưới thư mục tạm riêng. Báo cáo chứa mốc bắt đầu/kết thúc, môi trường, ID thật, các bước, hash kỳ vọng/khôi phục, vị trí dữ liệu, phần chưa kiểm thử và phân biệt fixture quá hạn. Báo cáo nằm ngoài Git, không chứa password. Chỉ chia sẻ báo cáo sau khi tự xem thông tin đường dẫn/tên máy có phù hợp hay không.

Lần demo độc lập sau nghiệm thu đã trả 0, báo cáo cuối PASS, đủ 5 hàng đối chiếu SHA-256 cho hai phiên bản và giải thích thuật ngữ bằng tiếng Việt. Truy vấn timer trước/sau vẫn cho `disabled/inactive`, lịch 02:00, `RandomizedDelaySec=5m`; không có thao tác thay timer.

## Tệp thay đổi trong đợt bổ sung

- Đã sửa: `backupctl.sh`, `lib/cli.sh`, `lib/common.sh`, `lib/config.sh`, `lib/operations.sh`, `lib/schedule.sh`, `config/example.json`, `scripts/demo.sh`, `scripts/verify.sh`.
- Đã thêm: `lib/status.sh`, `lib/status.jq`, `tests/status.sh`, `tests/demo.sh`, `tests/fixtures/systemctl`.
- Đã Việt hóa/cập nhật, giữ nguyên tên và liên kết: `README.md`, `docs/QUICKSTART.vi.md`, `docs/SYSTEMD.md`, `docs/DEMO.vi.md`, `docs/TEST-RESULTS.md`, `docs/REFERENCES.md`.
- Giữ nguyên bộ `tests/integration.sh`, mẫu service/timer vận hành, trình cài dependency và những phần không thuộc phạm vi thay đổi. Không khởi tạo Git hoặc sửa giấy phép/tài liệu bên thứ ba.
