# Kết quả nghiệm thu quản trị chính sách, lịch và bảo trì — đợt 5

Ngày **24/11/2026**, Asia/Ho_Chi_Minh. [Hướng dẫn nâng cấp demo/admin cũ, quyền và hoàn nguyên](WEB-MANAGEMENT.md). Báo cáo phân biệt Restic thật, HTTP TestClient (gọi ứng dụng trong tiến trình), HTTP loopback (server cục bộ thật), Chrome thật và systemd mock (bộ mô phỏng).

## Bảo toàn và kiểm thử nền

- Đọc yêu cầu, code config/schedule/check/retention, khóa/audit, adapter/security, worker/jobs/migration, tài liệu các đợt trước; không có AGENTS.md áp dụng trong các đường dẫn đã kiểm tra.
- `git status --short` báo `fatal: not a git repository (or any of the parent directories): .git`. Không init/reset/clean/commit/push. Bản đối chiếu chỉ mã nguồn/tài liệu ở `/tmp/backupctl-admin-baseline.PiEpdP`; không chép settings, mật khẩu, SQLite/session hoặc kho đang dùng.
- Trước sửa: **109 ca web đạt**, không skip, **452,34 giây**; **46 nhóm Bash đạt** (27 tích hợp + 17 status + 2 demo), bash -n 16 file và ShellCheck đạt.
- Không tạo lại demo/tài khoản Vu, nâng DB thật, sửa settings đang mở trong IDE, cài/đổi/bật/tắt timer thật hoặc cài service web/worker. Mọi ghi kiểm thử dùng runtime/config/state/kho và HOME tạm riêng dưới `/tmp`.
- Có đọc trạng thái user manager và kiểu dữ liệu `busctl` để đối chiếu parser; đây là truy vấn chỉ đọc, không phải bằng chứng timer kích hoạt backup.

## Tổng kết chạy lại

Sau sửa, nhóm liên quan `test_management.py`, `test_management_browser.py`, `test_systemd_control.py`: **29 đạt**, không skip/xfail, **233,17 giây**. Đây là lượt nhóm, tách biệt với lượt web đầy đủ; không cộng các lượt chạy lại thành số ca duy nhất.

**Lượt web đầy đủ sau sửa: 138/138 ca đạt, không skip/xfail, 698,45 giây**. Ca Chrome có cổng chờ bắt buộc đã đạt trong chính lượt đầy đủ này. [Log nguyên bản](test-output/stage5-web.log).

**Lượt Bash nghiệm thu cuối sau sửa: 46 nhóm đạt** (27 tích hợp + 17 trạng thái + 2 demo); bash -n **18 file**, ShellCheck đạt. Chạy sau khi lượt web đã kết thúc, không song song bộ nặng. [Log Bash nguyên bản](test-output/stage5-bash.log). **Ruff đạt, 46 file Python đúng định dạng, `pip check` không có dependency lỗi**; không thêm dependency. [Log chất lượng mã và dependency](test-output/stage5-quality.log). Cảnh báo thư mục cache pip không ghi được chỉ làm vô hiệu hóa cache, không làm kiểm tra dependency thất bại. Bộ kiểm tra có một cảnh báo tương thích Starlette/HTTPX có sẵn từ nền, không tắt bảo vệ để vượt kiểm thử.

Kiểm tra tài liệu: **16 file Markdown, 76 khối Bash**, cú pháp Bash và liên kết nội bộ không có lỗi. [Kết quả kiểm tra tài liệu](test-output/stage5-documentation.json). Sau nghiệm thu không còn tiến trình pytest hoặc server/worker kiểm thử được bỏ lại.

Lệnh kiểm tra từ thư mục gốc:

```bash
web/.venv/bin/python -m pytest -c web/pyproject.toml -q
bash scripts/verify.sh
web/.venv/bin/ruff check web/app web/tests
web/.venv/bin/ruff format --check web/app web/tests
web/.venv/bin/python -m pip check
```

Môi trường: Python 3.14.4, Restic 0.18.1, FastAPI 0.165.0, SQLAlchemy 2.0.58, pytest 9.2.0, Playwright 1.65.2, Chrome 155, ShellCheck 0.11.0. Các dependency giữ nguyên giấy phép và thông báo bản quyền.

## Ca Chrome lỗi trong lượt đầy đủ và cách sửa

Lượt trước khi tiếp tục có **134 đạt, 1 lỗi**, 681,00 giây. Ca lỗi là `test_real_management_browser_policy_check_retention`, tại bước chờ job đổi chính sách; phản hồi thật của job là `failed`, `configuration_busy`, CLI **75**. Lượt riêng cùng ca sau đó đạt 33,11 giây; không dùng lượt riêng đó để nhận là cả bộ đã đạt.

Đã kiểm tra cây tiến trình: không còn lượt Đợt 5 chạy. Có ba pytest Codex cũ treo hơn 10 giờ, cha là sandbox Codex, đúng workspace/argv/start-time, không có tiến trình con và chờ futex. Chúng được kết thúc riêng bằng pidfd sau khi xác minh; không kill nhóm, Chrome cá nhân, terminal, web hoặc worker của người dùng. Các bộ nghiệm thu tiếp theo chạy tuần tự, không chồng bộ nặng.

Nguyên nhân nằm ở vòng đời khóa ứng dụng: sau đăng nhập, trang Tổng quan bắt đầu `status`; chuyển trang không bảo đảm truy vấn server đã kết thúc. Bash đã nạp xong config vào bộ nhớ nhưng còn giữ khóa cấu hình chia sẻ suốt lúc đọc snapshot và tổng hợp status. Worker đổi chính sách cần khóa độc quyền không chờ, nên nhận mã 75. Kho/config/runtime riêng và cổng riêng không giải quyết tranh khóa trong **cùng phiên sử dụng** này. Không có bằng chứng lỗi do dữ liệu fixture dùng chung hoặc cổng chưa dọn.

Ca tái hiện mới `test_policy_update_while_status_reads_validated_config_snapshot` giữ chính xác nhánh Restic snapshots bằng tín hiệu file trong `/tmp`, cho worker đổi chính sách khi status chắc chắn chưa xong. Trước sửa, ca này thất bại đúng `configuration_busy`, mã 75 trong **6,72 giây**, độc lập với các test khác.

Sửa tại `lib/cli.sh` và `lib/common.sh`: status giữ khóa lúc nạp/kiểm tra cấu hình, đóng fd trước truy vấn kho dài, rồi đọc báo cáo từ bản cấu hình trong bộ nhớ. Không mở khóa của tiến trình khác bằng `LOCK_UN`, không bỏ kiểm tra phiên bản, không thay khóa của backup/restore/check/retention. Báo cáo đang chạy còn ngưỡng cũ đúng tại lúc nó nạp cấu hình; lần GET tiếp theo phải có ngưỡng mới. Ca tái hiện kiểm tra cả hai điều này và yêu cầu status còn sống khi policy đã thành công.

Ca Chrome cũ được giữ toàn bộ kiểm tra và thêm cổng chờ cho lần snapshots đầu tiên, buộc điều hướng từ Tổng quan sang Chính sách trong khi truy vấn cũ còn chạy. Sau xác nhận áp dụng mới cho truy vấn cũ tiếp tục. Executable của test chỉ trì hoãn rồi chuyển tiếp nguyên đối số tới **Restic thật**; không dựng JSON thành công hoặc sửa trạng thái job. Không skip/xfail, giảm assertion hoặc tăng timeout để vượt kiểm thử. Cổng chờ được mở và browser được đóng trước teardown server ngay cả khi assertion lỗi, tránh để lại cây tiến trình test.

Log được giữ nguyên thông báo đầu ra làm bằng chứng: [lượt web trước sửa, 134 đạt/1 lỗi](test-output/stage5-web-before-fix.log), [tái hiện tranh khóa trước sửa](test-output/stage5-status-race-before-fix.log), [29 ca liên quan sau sửa](test-output/stage5-related.log). Các log này chỉ dùng dữ liệu thử, không chứa settings/session/mật khẩu của người dùng.

## Phạm vi bằng chứng mới

| Nhóm | Nội dung đối chiếu |
|---|---|
| Quyền/xác thực | Ba quyền mới mặc định false; không suy ra từ backup/restore. Chưa login 401, thiếu CSRF/Origin sai 403, có trường lạ/kiểu sai 422 |
| Chính sách thật qua Bash | Preview giữ nguyên byte file; xác nhận worker cập nhật, API/CLI/status đọc cùng ngưỡng mới, file 600, không tạo snapshot; audit trước/sau đúng correlation |
| Lỗi ghi/audit cuối | Mv cấu hình lỗi giữ nguyên byte file cũ; khi đã ghi nhưng mất audit end, CLI 73 và job interrupted cần review, giữ before/after để đối chiếu |
| Tham số/fingerprint | Ngưỡng 0, retention âm/tất cả 0, boolean hoặc nguồn tùy ý bị từ chối; fingerprint cũ 409, gửi lại đúng key trả job cũ |
| Hàng đợi/đồng thời | Job queued/running/interrupted chặn chính sách; ba enqueue đồng thời cùng key chỉ một ID; key khác bị chặn khi còn job |
| Truy vấn Tổng quan còn chạy | Chính sách vẫn hoàn tất trong khi status bị giữ ở nhánh đọc snapshots; status dùng ngưỡng đã nạp cũ, GET mới dùng ngưỡng mới; Chrome điều hướng tái hiện cùng tình huống |
| Khóa CLI và API | Khóa cấu hình độc quyền bên ngoài chặn enqueue; khóa chia sẻ bên ngoài chặn worker đổi chính sách với mã 75 và file giữ nguyên. Khóa là inode thực cả Bash/Python dùng, không phải chỉ mock DB |
| Migration schema 4 → 5 | Chạy hai lần, giữ nguyên hàng dữ liệu và DDL của admin/session/rate-limit/worker/backup/restore, thêm bảng management; không sửa sqlite_master hoặc drop/recreate bảng cũ |
| Check Restic thật | Metadata và read-data trên kho tạm; CLI 0, summary/audit đúng job; snapshot count và `last_full_backup` giữ nguyên |
| Retention Restic thật | Hai snapshot, keep-last=1 và ba quy tắc còn lại 0; Restic trả một giữ/một dự kiến xóa, API phân trang và fingerprint đúng, toàn bộ ID/số snapshot không đổi |
| Đầu ra bảo trì | Bộ thu giữ danh sách hữu hạn, phát hiện vượt ngưỡng, không giữ secret trong chẩn đoán; thiếu hoặc sai digest không thành bằng chứng hoàn tất |
| Timeout/crash bảo trì | Bash/worker thật với executable kiểm soát chờ ở nhánh kiểm tra. Chỉ cây do worker tạo bị dừng, sleep ngoài job còn sống; restart không chạy lại, một audit start, interrupted chặn tiếp |
| Systemd có trạng thái giả | Cài mới chưa bật; đổi giờ/bật/tắt qua worker và Bash thật, đối chiếu before/after. Dùng HOME/unit-dir riêng; `systemd-analyze calendar/verify` thật chạy offline |
| Phạm vi unit | Từ chối unit khác config, drop-in đã nạp/chưa nạp, argv có hiệu lực khác, EnvironmentFiles, timer kích hoạt sai service hoặc bus mất; không phát lệnh điều khiển khi chưa xác minh |
| Calendar/phiên bản unit | Giờ 24/phút 60/boolean/calendar tùy ý và calendar bị công cụ từ chối không thay unit; file đổi sau enqueue khiến worker từ chối trước ghi |
| Lỗi nhiều bước | Mv file thứ hai hoặc reload lỗi phục hồi unit vắng mặt; enable đã bật nhưng start lỗi phục hồi disabled/inactive. Rollback không xác minh được chuyển interrupted cần review |
| Hồi quy cũ | Toàn bộ 109 ca xác thực/HTTP/adapter/dashboard/backup/restore cũ được giữ; có restore v1/v2/file xóa nhầm/tiếng Việt/glob và đối chiếu SHA-256, timeout/crash và freshness |

Các ca check bị ngắt dùng executable giả có kiểm soát, không nhận là đã thử mọi cách Restic thật có thể hỏng giữa chừng. Các ca check/retention bình thường dùng Restic thật. Systemd control dùng mô phỏng, **không chứng minh timer thật đã chạy**, reboot, đăng xuất hay lingering hoạt động.

## Chrome và ảnh giao diện

Luồng trình diễn dùng Chrome không có profile cá nhân, server HTTP/SQLite/worker/Bash/Restic thật và tài khoản giả trong runtime tạm:

1. Đăng nhập → Chính sách, đổi ngưỡng 48 → 7 giờ và keep-last=1, ba quy tắc khác 0 → preview trước/sau → xác nhận → job hoàn tất và ghi “đã áp dụng”.
2. Tổng quan hiển thị ngưỡng 7 giờ; Chính sách đọc lại đúng số.
3. Kiểm tra cấu trúc qua worker hoàn tất, chi tiết gọi đúng “kiểm tra cấu trúc kho”, ghi rõ không tạo snapshot.
4. Xem trước retention → mở bảng hai hàng giữ/dự kiến xóa, count 1/1, nhãn chưa xóa dữ liệu; snapshot count sau toàn luồng giữ nguyên.
5. Kiểm tra tràn ngang ở 390×844, chụp ảnh và theo dõi lỗi console/pageerror. Desktop 1366×768; phần lịch đọc phạm vi unit thật nhưng nút điều khiển bị khóa khi chưa chứng thực cấu hình tạm.

Ảnh đã được mở và xem trực quan, có chỉnh khoảng cách giữa hai panel (khối nội dung) và trình bày dòng tác vụ không tạo snapshot:

- [Chính sách và bảo trì](screenshots/policy-maintenance.png), [xác nhận đổi chính sách](screenshots/policy-confirmation.png).
- [Chi tiết check](screenshots/maintenance-check-job.png).
- [Kết quả retention](screenshots/retention-preview.png), [bản màn hình nhỏ](screenshots/retention-preview-mobile.png).
- [Chính sách màn hình nhỏ](screenshots/policy-mobile.png).
- [Phạm vi lịch và chặn điều khiển](screenshots/schedule-scope.png).

Ngoài bảy ảnh mới, lượt Chrome hồi quy cũng tạo lại 20 ảnh có sẵn trong `docs/screenshots/` theo code hiện tại. Ảnh chỉ chứa dữ liệu giả/đường dẫn test, không có password, token hoặc settings/SQLite. Kiểm thử Chrome không chứng minh mọi trình duyệt đều tương thích.

## File triển khai

| Phần | File |
|---|---|
| Bash | `backupctl.sh`, `lib/common.sh`, `lib/cli.sh`, `lib/schedule.sh`; mới `lib/management.sh`, `lib/systemd_control.sh` |
| Quyền và lưu trữ | `web/app/settings.py`, `models.py`, `migrations.py`, `manage.py`, `job_schemas.py`; mới `management_schemas.py`; mẫu `web/settings.example.json`, phiên bản `web/pyproject.toml` |
| API và điều phối | `web/app/main.py`, `routes/jobs.py`, `routes/pages.py`, mới `routes/management.py`; `services/cli_adapter.py`, `services/jobs.py`, mới `services/config_lock.py`, `services/management.py`, `services/management_results.py` |
| Worker/tiến trình | `web/app/worker.py`, `web/app/process_guard.py`; heartbeat và xử lý bằng chứng mở rộng chung ba bảng |
| Giao diện | `web/app/templates/dashboard.html`, `static/dashboard.js`, `static/jobs.js`, `static/api.js`, `static/console.css`, mới `static/management.js` |
| Kiểm thử mới | `web/tests/test_management.py`, `test_systemd_control.py`, `test_management_browser.py`; không bỏ các ca cũ |
| Tài liệu | `README.md`, `web/README.md`, `docs/DASHBOARD.md`, `SYSTEMD.md`, `REFERENCES.md`, `WEB-JOBS.md`, `WEB-RESTORE.md`; mới hướng dẫn và báo cáo đợt 5 này; bảy ảnh mới, 20 ảnh hồi quy được tạo lại và log ở `docs/test-output/` |

Không sửa file giấy phép/tài liệu thư viện hoặc unit template gốc của bên thứ ba; không chép kho, mật khẩu, database/phiên vào workspace. Kết quả các đợt trước là bằng chứng lịch sử, không thay số đợt cũ thành số kiểm thử mới.

## Giới hạn bàn giao

- Không tự áp dụng schema 5 hoặc quyền mới lên demo thật; người dùng chủ động làm theo [lệnh vận hành](WEB-MANAGEMENT.md) và giữ bản sao DB trước nâng cấp.
- Chưa chứng thực timer/user service đang dùng thực sự trigger backup đúng lịch trong đợt này; chỉ đọc trạng thái, không thay đổi.
- Không chiếm quyền unit cũ/khác phạm vi. Định dạng không chứng thực, override hoặc thuộc tính thiếu đều chặn điều khiển.
- Không retention apply/xóa snapshot/unlock, AI/SFTP, scheduler Python hoặc tự cài service web/worker. Không suy ra dung lượng thu hồi từ preview.
- Preview là ảnh chụp quyết định tại một thời điểm; kho/chính sách đổi cần tạo preview mới. Vượt giới hạn lưu bị từ chối, không dùng danh sách bị cắt.
- Khóa phối hợp các lệnh CLI tuân thủ quy trình; không chống người cùng UID chủ động sửa file/program ngoài cơ chế này. Chưa điều phối nhiều runtime/database độc lập quản trị cùng một cấu hình.
