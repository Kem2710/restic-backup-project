# Kết quả kiểm thử dashboard đợt 2

Bản ghi lịch sử của đợt tương ứng. Mở rộng hiện tại và bằng chứng đợt 4 ở [WEB-RESTORE.md](WEB-RESTORE.md), [WEB-RESTORE-TEST-RESULTS.md](WEB-RESTORE-TEST-RESULTS.md).

Kết quả đợt 3 được ghi riêng ở [WEB-JOBS-TEST-RESULTS.md](WEB-JOBS-TEST-RESULTS.md); hướng dẫn nâng cấp tại [WEB-JOBS.md](WEB-JOBS.md). Nội dung dưới đây là bằng chứng nền đợt 2.

Ngày **24/11/2026**, Asia/Ho_Chi_Minh. Phân biệt test HTTP/template, fake API (phản hồi giả có kiểm soát), tích hợp Restic thật và kiểm tra bằng Chrome thật. Không coi kiểm tra HTML là đã nhìn thấy giao diện trong trình duyệt.

## Nền trước thay đổi

Workspace được đọc thực tế: backend đợt 1, SQLite/SQLAlchemy, xác thực/CSRF/Origin/rate-limit và adapter bất đồng bộ đã có; chưa có Jinja2/dashboard. `git status --short` tiếp tục báo `.git` không phải kho hợp lệ trong môi trường cung cấp. Không init/reset/clean/commit/push. Bản đối chiếu mã nguồn trước sửa tại `/tmp/backupctl-ui-baseline.enz4u4`, không sao chép kho/password/runtime cá nhân.

- Backend nền trước sửa: **34 ca đạt**, một cảnh báo bên thứ ba Starlette/HTTPX như đợt 1.
- Bash nền trước sửa: **46 nhóm đạt** (27 integration + 17 status + 2 demo), `bash -n` trên 15 file và ShellCheck đạt.
- Runtime/account đợt 1 không bị di chuyển, xóa hay tạo lại. Không chạy công cụ demo mới vào home thật; các lần kiểm thử dùng HOME tạm dưới `/tmp`.

## Môi trường

Ubuntu 26.04.1 LTS, tài khoản thường UID 1000; Python 3.14.4; Bash 5.3.9; Restic 0.18.1. Giữ FastAPI/SQLAlchemy và khóa dependency đợt 1. Thêm Jinja2 3.1.6, MarkupSafe 3.0.4; Playwright 1.65.2 chỉ cho kiểm thử. Dùng **Google Chrome 155.0.8059.39 đã cài**, profile (hồ sơ trình duyệt) tạm, không dùng profile cá nhân.

Bootstrap 5.3.9 CSS/JS được lưu local cùng giấy phép MIT. Noto Sans Regular/SemiBold từ gói Ubuntu, giữ thông báo giấy phép gốc. Icon SVG là vector của project; không thêm thư viện frontend hoặc bước build Node. `requirements.lock` cập nhật phiên bản đã cài trong venv, không cài package Python hệ thống, không sudo/apt.

## Phạm vi kiểm chứng tự động

Nghiệm thu tổng: **60 ca đạt, không skip**, mã thoát 0 (`60 passed, 1 warning`). Sau chỉnh cách hiển thị Result thiếu timestamp và lịch hằng ngày, bộ Chrome đã chạy lại: **15 passed, 45 deselected, 1 warning**, mã thoát 0. Cảnh báo Starlette/HTTPX giữ nguyên, không tắt.

Bash sau sửa: **46 nhóm đạt**, mã thoát 0; `bash -n` trên **16 file**, ShellCheck đạt. Ruff check/format đạt trên **25 file Python**; `pip check` không có dependency hỏng. Kiểm tra toàn bộ tài liệu hiện tại có **55 khối lệnh Bash** qua `bash -n`, liên kết nội bộ hợp lệ.

| Nhóm | Cách kiểm chứng |
|---|---|
| 34 ca backend cũ | Giữ auth, adapter, expiry/logout, CSRF/Origin, rate-limit, parser/lỗi/timeout, tích hợp kho thật và HTTP loopback |
| 10 ca HTTP/template mới | Chưa login chuyển login cho 5 trang; 4 trang đã login có vỏ HTML không chứa dữ liệu/token; hết hạn và tài nguyên local/CSP |
| 1 ca công cụ demo | Hai lần tạo trong HOME tạm, hai workspace khác nhau, mỗi kho có hai snapshot Restic thật, config cũ giữ hash, password/settings quyền 600, không tạo DB/admin; chặn tạo trong project |
| 15 ca Chrome | Login/logout, UI bốn trang, ảnh desktop/mobile, console/network, chi tiết/copy ID/toast, lỗi/partial/stale, phân trang/empty, XSS, expiry, lịch, pending login, polling/backoff/tab ẩn và reduced-motion |

Các ca browser dùng API thật/Restic thật cho bộ ảnh và luồng chính. Lỗi 207/403/429/502/503/504, unknown/overdue, phân trang 12 mục và XSS được Playwright chặn/tạo **chỉ trong test**, không cài fixture vào code sản phẩm và không đổi log thật để làm cảnh báo.

## Hành vi và bằng chứng

| Hành vi | Kết quả/giới hạn |
|---|---|
| Bảo vệ trang và API | Trang chưa login chuyển `/login`; API vẫn 401; không mở tài liệu API công khai |
| Vỏ HTML | Không có đường dẫn config/kho, audit hay token nhúng ban đầu; dữ liệu lấy sau xác thực, no-store |
| Login thực | Nhập kín, hiện/ẩn, trạng thái gửi khóa nút, lỗi tiếng Việt; đăng nhập đến dashboard |
| Logout thực | Browser gọi API có CSRF/Origin; API quản trị trả 401 sau khi đăng xuất |
| Phiên hết hạn | Dừng/xóa UI, đóng/xóa chi tiết, yêu cầu login; tránh vòng redirect nếu trạng thái phiên đổi giữa API/trang |
| Trạng thái overview | fresh/unknown/overdue đúng API; status 207 giữ phần dữ liệu và có nhãn “Báo cáo một phần” |
| Lỗi làm mới | Giữ kết quả cũ cùng trang với “Dữ liệu cũ”, thời điểm và lỗi; không đổi thành thành công |
| Snapshot | Bảng, chi tiết dialog, Escape, copy ID 64 ký tự và toast, phân trang/rỗng; không có size giả hoặc restore |
| Nhật ký | Hiện tác vụ CLI, giai đoạn, kết quả, mã, thời lượng; cửa sổ/available/has_more đúng schema; không nói là toàn lịch sử |
| Lịch | Tách disabled/inactive, missing unit và bus lỗi; service inactive-success không bị xem là mất kết nối; null không thành 1970 |
| XSS | HTML trong đường dẫn và audit chỉ là text; không có ảnh/script được tạo từ payload, kể cả trong dialog |
| Polling | Trang hiện tại, mặc định 30 giây; lỗi giãn 60 giây lần đầu, tab ẩn dừng; không thêm request khi nút đang xử lý |
| Chuyển động | Tôn trọng reduced-motion; skeleton tĩnh, spinner chỉ khi truy vấn, toast ngắn; không có tiến độ/số liệu realtime giả |
| Console và tài nguyên | Luồng thật không có pageerror/console error và không gửi request ra ngoài origin; font/Bootstrap/icon đều local |
| Responsive | Kiểm tra không tràn ngang ở 1366x768, 1920x1080, 768x900, 390x844; sidebar trên mobile đóng/mở, Escape/focus |
| API đọc không ghi | Browser đối chiếu config/audit và danh sách file snapshot trước/sau xem/làm mới các trang; không đổi |
| Demo bền vững | Tạo mới dưới home theo thiết kế, được chạy test dưới HOME tạm; không nhận là đã quan sát reboot thật |

## Các lỗi phát hiện và đã sửa

- Checkbox/select Bootstrap dùng SVG data URI bị CSP chặn: thay bằng SVG local qua CSS riêng, **không** nới `img-src` hoặc bật unsafe-inline/unsafe-eval.
- Snapshot mobile được chụp khi sidebar đang chuyển động: phép kiểm tra chờ sidebar đóng hẳn trước ảnh; sidebar đóng được inert (không nhận focus).
- API 401 mô phỏng trong khi cookie server vẫn hợp lệ có thể lặp chuyển hướng login/dashboard: trang login cho phép xác thực lại khi nhận cờ hết phiên, không để lặp hoặc lộ dữ liệu.
- Bản ghi bắt đầu có `result=running` không được diễn giải là một tác vụ cũ còn chạy: UI ghi “Đã bắt đầu”, giữ giai đoạn rõ.
- Kiểm tra gửi login lặp phải đợi request sau bước CSRF, không khẳng định theo trạng thái nút sớm hơn lúc network gửi. Test được sửa để kiểm tra hành vi thực, không bỏ điều kiện.
- Tăng cỡ chữ của ngày giờ, kết quả và nhãn quan trọng sau khi xem ảnh, giữ đường dẫn xuống dòng và độ tương phản.
- `Result=success` mặc định nhưng không có timestamp không được tô thành một lần chạy thành công: UI ghi “Chưa xác minh (Result: success)”. Lịch hằng ngày được diễn đạt từ chính biểu thức API, không dựng giờ chạy mới.

## Ảnh trực quan

Các ảnh được chụp qua Chrome bằng dữ liệu giả đã backup thật, sau đó được mở để xem bố cục. Desktop: [Tổng quan](screenshots/dashboard.png), [Snapshot](screenshots/snapshots.png), [Nhật ký](screenshots/audit.png), [Lịch](screenshots/schedule.png), [Login](screenshots/login.png). Có ảnh `*-mobile.png` cho 390x844.

Ảnh không chứa password/token; username là admin thử, đường dẫn đều từ HOME giả. Không sao chép database hoặc audit runtime vào project để bàn giao. Các cảnh báo timer disabled/phạm vi chưa xác minh vẫn giữ trong ảnh, không sửa thành healthy giả.

## Giới hạn còn lại

- Chỉ kiểm chứng Chrome nêu trên; chưa có ma trận Firefox/Safari, thiết bị thật hoặc công cụ đọc màn hình. Kiểm tra focus/label/keyboard không thay thế đánh giá khả năng tiếp cận toàn diện.
- Không chạy reboot vật lý, logout/lingering, ổ ngoài, HTTPS/public hoặc timer kích hoạt thật trong đợt này. Công cụ demo dùng đường dẫn dưới home để tránh `/tmp`, không phải bảo đảm chống mất ổ.
- Snapshot schema không có kích thước; không có cột/biểu đồ dựng thêm. Audit chỉ cửa sổ log hiện tại; status có thể đọc lịch sử xoay theo CLI nhưng UI không nhận audit toàn hệ thống.
- Một cảnh báo Starlette về TestClient/HTTPX tiếp tục được hiển thị, không tắt hoặc che warning. Không đổi bảo vệ auth để làm test qua.
- Test khi thiếu Chrome sẽ skip có thông báo; các kết quả đã ghi ở đợt này dùng Chrome thật. Không dùng HTTP template tests làm bằng chứng trực quan.
- Không thêm thao tác ghi kho/config/timer, worker, AI/API key, cloud, Docker hoặc public deployment. Đợt 3 chờ yêu cầu riêng.

## Chạy lại

```bash
bash scripts/verify.sh
web/.venv/bin/python -m ruff check web
web/.venv/bin/python -m ruff format --check web
web/.venv/bin/python -m pytest -c web/pyproject.toml -m 'not browser' -q
web/.venv/bin/python -m pytest -c web/pyproject.toml -m browser -q
web/.venv/bin/python -m pip check
```

[Hướng dẫn mở dashboard/demo bền vững](DASHBOARD.md) và [backend/auth đợt 1](../web/README.md). API nghiệp vụ giữ nguyên envelope và schema; thay đổi chỉ thêm route HTML/static và mở CSP cho CSS/font/icon cùng origin. Không thay schema SQLite hoặc database đang sử dụng.

## Danh sách tệp thay đổi

- Thêm `web/app/routes/pages.py`, `web/app/templates/{base,dashboard,login}.html`, `web/app/static/{console.css,dashboard.js,api.js,ui.js,icons.svg,favicon.svg,check.svg,chevron.svg}`.
- Thay login tĩnh cũ bằng Jinja2, cập nhật `web/app/static/login.js`, `web/app/main.py`, `web/pyproject.toml`, `web/requirements.lock`.
- Thêm Bootstrap/font local và giấy phép tại `web/app/static/vendor/`; icon SVG viết cho project.
- Thêm `scripts/prepare-web-demo.sh`, `web/tests/{test_pages,test_persistent_demo,test_browser}.py`, hai tài liệu DASHBOARD và 10 ảnh trong `docs/screenshots/`.
- Cập nhật `README.md`, `web/README.md`, chú thích lịch sử trong `docs/WEB-TEST-RESULTS.md`. Lõi Bash, adapter/API read, settings, models/security và database hiện có không đổi.
