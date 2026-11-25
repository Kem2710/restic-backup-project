# Báo cáo kiểm thử và giới hạn nghiệm thu Đợt 7

Ngày làm việc: 24/11/2026, múi giờ Asia/Ho_Chi_Minh. **Đã đối chiếu nghiệm thu vận hành thật lúc 22:25:34 +07**: web/worker bằng systemd sau reboot/đăng nhập, backup/restore/check/retention preview và hai lần backup trong phiên bật timer. Người dùng đã thực hiện các thao tác vận hành; lần cập nhật này chỉ đọc bằng chứng trên máy và sửa tài liệu, không chạy thêm backup hoặc thay code/settings/unit/DB. AI thật thành công vẫn tạm hoãn.

Bằng chứng cuối: [JSON đã lọc từ systemd, journal, SQLite, audit, snapshot và SHA-256](test-output/stage7-live-acceptance.json). Mốc trước chuyển đổi và kết quả kiểm thử tự động bên dưới được giữ làm lịch sử, không dùng để mô tả trạng thái hiện tại.

## 1. Khảo sát và bảo toàn trước chuyển đổi — mốc lịch sử

- Đã đọc yêu cầu Đợt 7, code quản trị/worker/CLI/systemd và tài liệu đang có. `git status --short` báo `fatal: not a git repository (or any of the parent directories): .git`; không có diff Git đáng tin để đối chiếu, không init/reset/clean/commit/push.
- Web PID 136094, worker PID 20971 tại thời điểm khảo sát; web giữ `127.0.0.1:8000`, settings đúng demo hiện có. Đây là PID ghi nhận lịch sử, không dùng để kill ở lần sau. Không dừng hoặc chạy thêm web/worker đang sử dụng.
- SQLite đọc bằng `mode=ro`: schema lớn nhất 6, admin `Vu` tồn tại; backup 2, restore 4, management 6 đều succeeded, không queued/running tại thời điểm đọc. Không tạo/migration/chỉnh DB, settings, admin hoặc demo.
- `backupctl.service` đang trỏ `~/.config/backupctl/config.json`, `XDG_STATE_HOME=~/.local/state`; khác config và state demo. Timer disabled/inactive, lịch 02:00, delay 5 phút, accuracy 1 phút, Persistent=yes, không drop-in được báo. Giữ nguyên. Hai unit web/worker mới chưa được cài.
- User manager truy cập được, systemd 259.9; `Linger=no`. Không bật lingering hoặc dùng sudo.
- Analysis `8028e791-8e64-41d9-8880-a6dfcc79ce1f` đọc được `failed / provider_unavailable`. Không gọi AI thật, không đọc key hoặc thay code/model/quyền/lịch sử AI. **successful live AI acceptance pending** — nghiệm thu AI thật thành công vẫn chờ.

## 2. Thay đổi

- `web/app/deploy_user.py`: CLI `preview`, `install`, `uninstall`, `rollback`; chỉ nhận settings đường dẫn tuyệt đối, đọc file làm nguồn duy nhất; kiểm tra quyền/venv/config/runtime/schema/admin, cổng, khóa worker, job chờ/chạy và AI còn hạn. Preview không tạo DB/lock. Có `--help`, không echo đối số lỗi hoặc dữ liệu Pydantic nhạy cảm.
- Hai template `systemd/backupctl-web.service.in`, `systemd/backupctl-worker.service.in`: Python venv tuyệt đối, môi trường sạch, bus đúng tài khoản, journal, restart có giới hạn, KillMode=mixed, thời hạn dừng riêng. Không thêm ràng buộc web theo worker hoặc sandbox chặn nguồn/kho/bus.
- Cài/thay/gỡ cần backup rõ ràng, thư mục mới, chỉ file đích đã liệt kê. Chặn mask/symlink/drop-in/fragment bên ngoài và unit đang active/enabled. `--replace` không bỏ qua các chặn này. Manifest/hash ngăn gỡ hoặc rollback đè thay đổi thủ công. Không start/stop/enable/disable; chỉ daemon-reload khi người dùng gọi thao tác thay đổi. Lỗi reload trả file trước đó và thử nạp lại, giữ backup.
- `web/tests/test_deploy_user.py`: kiểm tra parser thật, đường dẫn dấu cách/dấu tiếng Việt/%, $, nháy, môi trường sạch, settings không bị biến môi trường ghi đè, cài/thay/gỡ/rollback, va chạm, lock/port, private file, trạng thái unit và lỗi reload bằng mô phỏng.
- Tài liệu tiếng Việt: triển khai, timer, checklist vận hành, báo cáo này; cập nhật liên kết trong README gốc, `web/README.md`, `docs/SYSTEMD.md`.

## 3. Kết quả kiểm thử tự động của bản code bàn giao

Các lượt sau đã chạy trước nghiệm thu vận hành thật. Lần cập nhật chỉ tài liệu này không chạy lại bộ web/Bash và không nhận chúng là kết quả mới ở 22:25.

Nhóm triển khai/worker/quản trị/scope: **74 đạt, 284,73 giây**, [log](test-output/stage7-related.log). Sau bổ sung kiểm tra DB ghi được, nhóm triển khai riêng: **26 đạt, 0,51 giây**, [log](test-output/stage7-deploy-final.log). Hai lượt là kiểm tra nhóm, không cộng để thay số ca duy nhất của bộ đầy đủ.

**Lượt web đầy đủ trên code cuối: 310/310 ca đạt trong 739,00 giây (12 phút 19 giây)**, không skip/xfail. Chrome thật nằm trong chính lượt đầy đủ, không dùng lượt chạy riêng để suy ra cả bộ đã đạt. [Log web đầy đủ](test-output/stage7-web.log).

**Bash: 46 nhóm đạt** (27 tích hợp + 17 trạng thái + 2 demo), `bash -n` đạt 18 file, ShellCheck đạt. Chạy sau khi lượt web kết thúc, không song song bộ nặng. [Log Bash](test-output/stage7-bash.log). Ca retention apply có sẵn của Bash chỉ thao tác kho tổng hợp trong `/tmp`, không áp dụng vào kho demo/người dùng; web không thêm retention apply.

**Ruff đạt, 66 file Python đúng định dạng, `pip check` không có dependency hỏng**, không thêm dependency. Pip cảnh báo cache `~/.cache/pip` không ghi được nên vô hiệu hóa cache; mã thoát kiểm tra vẫn 0, không sửa quyền thư mục người dùng. [Log chất lượng](test-output/stage7-quality.log), [mã thoát từng lệnh](test-output/stage7-quality.json).

Môi trường kiểm tra: Python 3.14.4, Restic 0.18.1, FastAPI 0.165.0, SQLAlchemy 2.0.58, pytest 9.2.0, Playwright 1.65.2, Ruff 0.17.6. Các bộ browser chọn Chrome thật qua `channel="chrome"`; không cài dependency hoặc tải browser trong Đợt 7.

[Metadata khảo sát chỉ đọc đã lưu](test-output/stage7-runtime.json) ghi nhận tiến trình, đường dẫn, trạng thái unit, schema/admin và mã lỗi analysis lịch sử, không chứa key/settings đầy đủ.

Bước xem trước trên demo thật: **đạt**; [JSON đã lọc](test-output/stage7-preflight.json). Cổng/khóa đang bận, hàng đợi trống, hai unit chưa có. Chỉ SELECT SQLite, kiểm tra file/khóa/cổng và đọc manager; parser verify tạo file tạm, không cài unit.

Kiểm tra tài liệu cuối: cú pháp khối Bash và liên kết nội bộ đạt; số file/khối/liên kết trong [JSON kiểm tra tài liệu](test-output/stage7-documentation.json). [Kiểm tra tiến trình sau nghiệm thu](test-output/stage7-process-check.json): không còn pytest hoặc `app.manage` dùng settings dưới `/tmp`; web PID 136094 và worker PID 20971 của demo vẫn chạy đúng settings. Không gửi tín hiệu cho tiến trình người dùng.

## 4. Nghiệm thu vận hành thật đã đối chiếu

### Web, worker và reboot/đăng nhập

Boot ID là mã nhận diện một lần khởi động máy. Journal có hai boot khác nhau: boot trước `3ce6ac67ae664bf58630a507e12d4afa` kết thúc khoảng 21:47:34; boot hiện tại `187ef2991df342178cf9e5c2c1336ace` bắt đầu 21:47:55. `loginctl` ghi user manager từ 21:48:48; cả hai unit có `Starting`/`Started` lúc **21:48:49**, worker báo sẵn sàng lúc **21:48:49.891**. Đây là bằng chứng hoạt động sau reboot/đăng nhập, không chỉ việc unit có trạng thái enabled.

Sau đó có restart có kiểm soát lúc 21:59:58–21:59:59 trong cùng boot. Khi đối chiếu cuối: `backupctl-web.service` và `backupctl-worker.service` đều **enabled, active/running**, PID lần lượt **23287 / 23283**, tiến trình nằm trong cgroup (nhóm tiến trình do systemd quản lý) đúng unit và đọc cùng settings demo. `GET /healthz` trả **HTTP 200**, `{"status":"ok"}`; cổng chỉ nghe `127.0.0.1:8000`; worker `idle`, heartbeat mới và khóa độc quyền còn giữ. Không có job queued/running trong ba bảng tác vụ khi kiểm tra.

`Linger=no` vẫn giữ nguyên. Đã chứng minh sau reboot **và đăng nhập**, chưa chứng minh tự chạy khi chưa đăng nhập hoặc sau phiên đăng xuất cuối cùng.

### Backup, restore, check và retention preview

Các job dưới đây đều có `state=succeeded`, mã CLI 0 và audit kết thúc đúng config/repository/hai nguồn demo. Snapshot backup cũng được đọc lại trực tiếp từ repository bằng Restic `snapshots --no-lock --no-cache`.

| Thao tác | Job | Hoàn tất (+07) | Bằng chứng |
| --- | --- | --- | --- |
| Backup | `eb9a5e9b-e13a-429d-b407-ef176e563f46` | 21:00:40 | Snapshot `db550c7d`, DB + audit + snapshot |
| Backup | `dc12b346-52e3-4cef-bffa-d3ec7e1baf3e` | 21:11:44 | Snapshot `9a76c2a6`, DB + audit + snapshot |
| Restore `report.txt` | `b8c8848e-74ec-4509-9b3a-366b574004c2` | 21:01:56 | File 55 byte khớp SHA-256 nội dung snapshot `db550c7d` |
| Restore file đánh dấu Đợt 7 | `ab129321-b758-4177-b079-cb846d7f1ca3` | 21:18:32 | File 39 byte khớp SHA-256 nội dung snapshot `9a76c2a6` |
| Check | `4d213800-834d-41a6-8ea7-7faa4e1f4be0` | 21:21:33 | `completed=true`, `mode=metadata`, `uncertain=false` |
| Retention preview | `5cbc9b0e-9bf6-4233-91eb-987af061bdb2` | 21:21:59 | `completed=true`, nhóm `host,paths`, 6 giữ / 0 bỏ trong kết quả xem trước |

SHA-256 là dấu băm để đối chiếu nội dung. Đã băm file đã restore và luồng `restic dump` của **đúng snapshot/path**; không in nội dung file hoặc tạo lần restore mới:

| File | SHA-256 của snapshot và file restore |
| --- | --- |
| `report.txt` | `a82a20741aea800a8676bc7634f791d6f77b884907c65a8f602aa7ec0313a7bd` |
| `stage7-20261124-211038-19526.txt` | `14bc13f72d471ecd70b104ac75305fc912a596fc6f6e28f23be5e0f49681e18e` |

File đánh dấu ở **nguồn hiện tại** có hash khác (`b7d8709d17bdaa03471f93776ddd5acd2bb07043b780e783de752cb1f05e2879`). Vì vậy kết luận đúng là restore khớp phiên bản trong snapshot, không khẳng định nó bằng nguồn đã thay đổi sau đó. `report.txt` hiện vẫn trùng cả nguồn và snapshot. Phạm vi này là hai file chọn riêng, chưa phải diễn tập khôi phục toàn bộ hệ thống. Check đã chạy là kiểm tra cấu trúc/metadata, không nhận là `check --read-data`. Preview xét 6 snapshot tại 21:21:59, trước hai snapshot timer; không phải retention apply và không chứng minh thao tác xóa dữ liệu.

### Timer thật: journal ↔ audit ↔ snapshot

Job cài lịch `b1088d14-6e12-4edf-a47c-f628efd08519` hoàn tất 22:00:53. Job đổi lịch `a8031061-8b32-4bff-a5c7-49ff0d3aa982` đặt lịch thử **22:08**; job bật timer `f10c892a-efef-47b0-94ab-e182279a70c4` hoàn tất 22:05:21. Không diễn giải thời điểm backup đầu tiên thành giờ OnCalendar 22:05.

| Service bắt đầu → kết thúc (+07) | Snapshot trong đúng kho | Audit kết thúc | Invocation ID trong journal |
| --- | --- | --- | --- |
| 22:05:21.500 → 22:05:22.579 | `13f3dc8d` | 22:05:22, success, mã 0 | `7f5d3d5117f34adf9c3579ed4a113b3e` |
| 22:09:17.238 → 22:09:18.277 | `b3d4be0a` | 22:09:18, success, mã 0 | `567f500fd6254375a178bf23a82e96a4` |

Invocation ID là mã một lần chạy service. Đã nối audit run ID có PID CLI **28715 / 30723** với dòng journal cùng PID và invocation; snapshot ID trong audit khớp bản ghi đọc trực tiếp từ Restic, cùng host `vku` và hai nguồn demo. Run ID đầy đủ và snapshot ID 64 ký tự nằm trong JSON bằng chứng. Dòng journal đầu còn có tiền tố `13f3dc8d`; dòng journal lượt hai không có ID snapshot, nên không khẳng định journal tự chứa `b3d4be0a`: lượt đó được nối qua PID/invocation và audit.

Timer có bản ghi bắt đầu 22:05:21.498 và dừng 22:11:35.869. Dấu thời gian file Persistent `~/.local/share/systemd/timers/stamp-backupctl.timer` là **22:09:17.237547**, khớp lần kích hoạt thứ hai. Lượt đầu chạy ngay sau bật timer, trước giờ thử 22:08; giữ đúng chuỗi thời gian này, không quy kết riêng nguyên nhân bù lịch khi thiếu log giải thích. Lượt 22:09 nằm sau giờ thử 22:08 trong cửa sổ delay/accuracy cấu hình. Đây là bằng chứng timer/service thật, tách khỏi mock systemd của bộ kiểm thử tự động.

### Trạng thái cuối và hoàn nguyên lịch

- Hàm `web_scope_json` hiện có trả **`state=matched`, `reason=verified`** khi được gọi riêng bằng thao tác chỉ đọc; không gọi `main` CLI để tránh tạo khóa/cache runtime.
- Config là `demo-20261124-093104-ObXYZy/control/config.json`; state là `demo-20261124-093104-ObXYZy/state/backupctl`; repository và hai nguồn đúng demo. Không còn dùng unit cũ trỏ config trong `~/.config/backupctl` ở mốc đầu.
- Lịch cuối **`*-*-* 02:00:00`**, timer **disabled, inactive/dead**, delay **300 giây**, accuracy **60 giây**, Persistent=true, không drop-in được nạp.
- Job tắt timer `c687118a-0a98-4176-afb0-ed9f7764b8e3` hoàn tất 22:11:36. Có lịch trung gian 14:00 ở 22:12:34; job `22661978-bb96-4353-acfc-503ac790f93c` đã trả đúng **02:00 lúc 22:17:05**. Không sửa lịch sử hoặc nhầm mốc trung gian với kết quả cuối.
- Bản `managed-before.json` và `managed-final.json` trong `~/.local/state/backupctl-timer-backups/demo.7iOnTO` đều ghi matched, 02:00, disabled/inactive. Đã trả **giờ và trạng thái bật/chạy**; giữ bộ unit managed cho phạm vi demo, không trả lại hai unit cũ khác config.

## 5. Phân biệt nguồn bằng chứng

| Phần | Bằng chứng | Giới hạn |
| --- | --- | --- |
| Cú pháp và triển khai unit | Parser thật ở lượt tự động; hiện có unit thật enabled/active và tiến trình đúng cgroup/settings | Cài/gỡ/rollback có lỗi được kiểm thử bằng mô phỏng; chưa tiêm lỗi rollback lên máy đang dùng |
| Web/worker và reboot | Journal hai boot, khởi động sau đăng nhập, restart 21:59, HTTP/heartbeat thật | Linger=no; chưa kiểm chứng chạy không đăng nhập hoặc crash cưỡng bức khi đang ghi trên máy thật |
| Backup/restore/check/retention preview | Restic thật trong test riêng và các job demo thật đã đối chiếu ở mục 4 | Hai restore chọn file; check metadata; không nhận là phục hồi toàn bộ hoặc đọc mọi byte kho |
| Timer | Hai lần chạy thật, journal/PID/invocation, audit, snapshot và stamp Persistent | Lịch cuối disabled/inactive; không cam kết backup khi máy tắt |
| Chrome | Chrome thật trong lượt 310 ca tự động | Lần đối chiếu tài liệu này không chạy lại browser hoặc tạo ảnh nghiệm thu mới |
| Gemini | Transport giả trong hồi quy và bản ghi lịch sử đọc từ SQLite | Không gọi API thật; chưa nhận AI thành công |

## 6. Lệnh tái chạy kiểm thử

Chỉ chạy tuần tự, không có lượt nặng khác đang chạy:

```bash
web/.venv/bin/python -m pytest -c web/pyproject.toml -q
bash scripts/verify.sh
web/.venv/bin/ruff check web/app web/tests
web/.venv/bin/ruff format --check web/app web/tests
web/.venv/bin/python -m pip check
```

Các lượt đầu phát triển tìm ra lỗi quote `WorkingDirectory`, ảnh hưởng quyền umask của fixture và cảnh báo unit bên thứ ba khi verify theo default.target người dùng. Đã sửa đúng serializer/fixture và cô lập search path cho kiểm tra cú pháp; không sửa unit bên thứ ba, bỏ test, skip/xfail hoặc tăng timeout test. Lượt sandbox ban đầu bị cấm socket/verify; các lượt nghiệm thu có quyền loopback phù hợp, vẫn chỉ dữ liệu thử nghiệm.

Kiểm tra riêng lần cập nhật tài liệu cuối: [cú pháp Markdown/Bash, liên kết và tính nhất quán bằng chứng](test-output/stage7-live-documentation.json). Không chạy lại bộ kiểm thử ứng dụng hoặc gửi job mới.

## 7. Kết luận và giới hạn bàn giao

Đã xác minh vận hành bằng systemd sau reboot/đăng nhập, backup/restore đối chiếu SHA-256, check metadata, retention preview và hai lần timer backup đúng kho demo. Trạng thái kết thúc là matched, 02:00, disabled/inactive; web/worker vẫn enabled/active. Lần cập nhật này chỉ đọc hệ thống và sửa tài liệu/bằng chứng đã lọc, không cài/start/stop/restart, gửi job hoặc thay settings/unit/DB.

Giữ giới hạn chưa kiểm chứng: chạy khi chưa đăng nhập/lingering, crash trong lúc ghi trên service thật, check đọc toàn bộ dữ liệu, restore toàn bộ hệ thống và nghiệm thu AI thật thành công. **successful live AI acceptance pending** vẫn giữ nguyên. Quy trình cho lần vận hành sau: [triển khai](DEPLOYMENT-SYSTEMD-USER.md), [timer và hoàn nguyên](TIMER-ACCEPTANCE.md), [checklist demo](OPERATIONS-ACCEPTANCE.md).

<!-- printf 'Noi dung da thay doi sau khi backup\n' > "$sample_file"
cat -- "$sample_file"

/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/restores/web-restore-895aeee6-eb07-48b4-b7e3-868e8ff0ed6c
read -r -p "Đích restore: " restore_target





restored_file="$restore_target$sample_file"

sha256sum -- "$video_dir/expected.txt" "$restored_file"

if cmp -s -- "$video_dir/expected.txt" "$restored_file"; then
  echo "PASS: File khoi phuc khop phien ban truoc."
else
  echo "FAIL: Can kiem tra lai."
fi


journalctl --user \
  -u backupctl.service \
  -u backupctl.timer \
  --since '2026-11-24 22:04:00' \
  --until '2026-11-24 22:10:00' \
  --no-pager
 -->



