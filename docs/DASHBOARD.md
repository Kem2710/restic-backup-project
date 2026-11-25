# Dashboard web — nền đợt 2 và mở rộng đợt 3–6

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

Giao diện **Restic Backup Console** chạy cùng backend FastAPI đợt 1 trên máy Ubuntu của bạn. Dashboard là bảng điều khiển tổng hợp; snapshot là bản ghi dữ liệu tại một thời điểm; audit là nhật ký tác vụ. Giao diện dùng Jinja2 để dựng vỏ trang, Bootstrap 5.3.9/CSS riêng và JavaScript thuần để đọc API cùng origin (cùng giao thức, host và cổng). Không có framework frontend hoặc bước build Node.

Đợt 3 đã thêm trang **Tác vụ** và backup thật có xác nhận khi server chủ động bật quyền. Hướng dẫn dùng lại demo/admin, migration SQLite và hai terminal tại [WEB-JOBS.md](WEB-JOBS.md); [kết quả mới](WEB-JOBS-TEST-RESULTS.md). Mặc định vẫn chỉ xem; các phần giới thiệu bốn trang bên dưới mô tả nền đợt 2.

Đợt 4 thêm **Xem file**, các cấp đường dẫn trong snapshot và restore có xác nhận vào target mới. Quyền restore độc lập, giữ thiết kế navy–xanh ngọc. [Hướng dẫn và migration](WEB-RESTORE.md), [kết quả và ảnh](WEB-RESTORE-TEST-RESULTS.md).

Đợt 5 thêm **Chính sách**, check/retention preview qua worker và điều khiển lịch có xác minh phạm vi. Đợt này dùng schema 5; không tạo lại demo/admin. [Nâng cấp và vận hành](WEB-MANAGEMENT.md), [nghiệm thu mới](WEB-MANAGEMENT-TEST-RESULTS.md). Phần bốn trang chỉ đọc và giới hạn đợt 2 bên dưới là mô tả lịch sử nền giao diện.

Đợt 6 thêm **Trợ lý phân tích sự cố** và trang kết quả rộng, giữ navy–xanh ngọc, tài nguyên local và xác nhận gửi ngoài. [Hướng dẫn AI](WEB-AI.md), [nghiệm thu và ảnh](WEB-AI-TEST-RESULTS.md).

## 1. Cài dependency trong môi trường riêng

Từ project, bằng tài khoản thường:

```bash
cd /home/tranvanvu/restic-backup-project
python3 -m venv web/.venv
web/.venv/bin/python -m pip install --no-cache-dir -r web/requirements.lock
web/.venv/bin/python -m pip check
export PYTHONPATH="$PWD/web"
```

Jinja2 3.1.6/MarkupSafe được thêm cho template; Playwright 1.65.2 chỉ dùng kiểm thử trình duyệt, không phải thành phần giao diện lúc chạy. Nếu đã có venv, lệnh tạo lại venv không xóa database bên ngoài project; không cần làm lại tài khoản. Không cài package Python hệ thống hoặc tự apt/sudo. Bootstrap, font và icon đã nằm trong project, không cần CDN lúc mở trang. Giữ giấy phép tại `web/app/static/vendor/`.

## 2. Tạo demo mới giữ được qua khởi động lại

Công cụ sau chỉ **khi bạn chủ động chạy**. Mặc định nó tạo thư mục mới dưới `$HOME/restic-backup-demos`, ngoài project/Git. Không dùng đường dẫn `/tmp` cũ của đợt 1, không di chuyển hoặc xóa runtime/tài khoản hiện có, không sửa cấu hình backup mặc định hoặc timer.

```bash
bash scripts/prepare-web-demo.sh
```

Công cụ in workspace, settings, báo cáo và **các lệnh chứa đường dẫn thực tế**, có thể copy chạy. Nó tạo hai nguồn (có đường dẫn chứa dấu cách), dữ liệu giả, hai snapshot bằng Restic thật, password file ngẫu nhiên quyền 600, config/state/restore/web runtime riêng. Không đọc/copy dữ liệu cá nhân, không in mật khẩu, không tạo admin mặc định, không ghi đè demo cũ. Mỗi lần chạy tạo một workspace mới; không cần chạy lại chỉ để khởi động server.

Có thể chọn thư mục chuyên biệt khác dưới home, vẫn ngoài project/Git:

```bash
bash scripts/prepare-web-demo.sh --base-dir "$HOME/restic-backup-demos"
```

Thư mục chứa có cấu trúc:

```text
~/restic-backup-demos/demo-YYYYMMDD-HHMMSS-XXXXXX/
  data/                   dữ liệu mẫu đã sửa phiên bản 2
  sample config/          nguồn thứ hai có dấu cách
  repository/             kho Restic với hai snapshot thật
  secure/password         file mật khẩu Restic, không in ra
  control/config.json     nguồn cấu hình backup duy nhất
  state/backupctl/         audit và cache của demo
  restores/               đích khôi phục riêng, ban đầu trống
  web-runtime/settings.json
  DEMO-REPORT.md           kết quả chuẩn bị, ID snapshot, không có password
```

SQLite `auth.sqlite3` chỉ được tạo dưới web-runtime khi bạn chạy init-db; không tạo lại database thật. Báo cáo của công cụ chuẩn bị không nhận là đã thử restore; diễn tập restore đầy đủ vẫn có trong `scripts/demo.sh` và bộ tích hợp. Không sửa timestamp hay tạo dữ liệu giả trong giao diện để làm cảnh báo trông thuận lợi.

Muốn chạy tuần tự và tự lấy đúng settings vừa in mà không gõ đường dẫn, dùng Bash:

```bash
(
set -euo pipefail
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
prepare_output=$(mktemp /tmp/backupctl-demo-prepare-output.XXXXXX)
bash scripts/prepare-web-demo.sh | tee "$prepare_output"
test "${PIPESTATUS[0]}" -eq 0
export BACKUPWEB_SETTINGS="$(sed -n 's/^Settings: //p' "$prepare_output")"
test -f "$BACKUPWEB_SETTINGS"
web/.venv/bin/python -m app.manage init-db
web/.venv/bin/python -m app.manage create-admin
web/.venv/bin/python -m app.manage serve
)
```

Khối lệnh chạy trong shell con và dừng nếu chuẩn bị/settings thất bại, tránh rơi về cấu hình mặc định ngoài ý muốn. Nếu một lệnh báo lỗi, dừng và xử lý trước khi sang lệnh sau. Nhập mật khẩu quản trị **kín hai lần** khi được hỏi, không đặt mật khẩu trong lệnh hoặc shell history (lịch sử lệnh). Password quản trị web khác password Restic do công cụ demo sinh. Không đọc/in password file khi trình diễn.

Mở **http://127.0.0.1:8000/login**, đăng nhập để đến tổng quan. Origin phải đúng `127.0.0.1:8000` nếu settings dùng địa chỉ này, không tự đổi sang localhost/cổng khác. Server chỉ bind 127.0.0.1; không có public deployment (xuất bản công khai).

## 3. Chạy lại sau mở terminal mới hoặc reboot

**Không chạy lại công cụ chuẩn bị, init-db hay create-admin chỉ để xem lại demo.** Dùng lại settings trong workspace dưới home đã tạo; công cụ có in nguyên lệnh này với đường dẫn thật:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-REPLACE/web-runtime/settings.json"
web/.venv/bin/python -m app.manage serve
```

Thay `demo-REPLACE` bằng tên chính xác đã in, hoặc chọn đúng settings bằng trình quản lý file. Đừng chọn ngẫu nhiên một demo chỉ vì nó mới nhất nếu bạn định dùng tài khoản của demo khác. Có thể lưu đường dẫn settings vào ghi chú riêng; file này không có plaintext password nhưng chứa đường dẫn quản trị nên vẫn giữ quyền riêng tư. Ctrl+C dừng server; không có service mới tự bật. Dữ liệu dưới home không dựa vào vòng đời `/tmp`, nhưng vẫn cần lưu password an toàn và bảo vệ ổ đĩa.

Nếu muốn dùng runtime/tài khoản đợt 1 còn tồn tại, chỉ trỏ `BACKUPWEB_SETTINGS` về file đó; UI mới dùng lại schema SQLite và xác thực cũ. Không tự import/copy cấu hình `/tmp` cũ khi đường dẫn nguồn/kho đã mất.

## 4. Các trang và cách đọc trạng thái

| Trang | Đường dẫn | Nội dung |
|---|---|---|
| Đăng nhập | `/login` | Nhập kín, hiện/ẩn mật khẩu, chặn gửi lặp; login thật có CSRF/Origin |
| Tổng quan | `/dashboard` | Kho, độ mới, backup đầy đủ có bằng chứng, lịch, nguồn, snapshot đúng phạm vi/toàn kho và cảnh báo |
| Snapshot | `/snapshots` | ID rút gọn/sao chép đầy đủ, thời gian, host, đường dẫn, chi tiết và phân trang |
| Nhật ký | `/audit` | Tác vụ CLI/timer, bắt đầu/kết thúc, kết quả, mã thoát, thời lượng và chi tiết được phép |
| Lịch sao lưu | `/schedule` | User manager, cài đặt/bật/tắt/hoạt động của timer, lịch, lần kích hoạt, kết quả service |

Các API `/api/status`, `/api/snapshots`, `/api/audit`, `/api/schedule` giữ hợp đồng đợt 1: `outcome`, `cli`, `data`, `error`. **Không thêm trường hoặc endpoint nghiệp vụ mới.** `GET /` chuyển đến login/tổng quan theo phiên; chưa login vào trang quản trị sẽ chuyển login, API vẫn trả 401. Template ban đầu không chứa dữ liệu kho/nguồn, token hay thông tin nhật ký; JavaScript chỉ tải sau khi kiểm tra phiên.

`fresh` = còn mới, `overdue` = quá hạn, `never-backed-up` = chưa có bản sao đúng phạm vi theo bằng chứng CLI, `unknown` = chưa xác minh. HTTP 200 hoặc outcome=ok chỉ xác nhận truy vấn, không tự biến backup thành fresh. Snapshot tồn tại không chứng minh backup đầy đủ; exit 3 là incomplete (không đầy đủ). Snapshot khác máy/bộ nguồn không chứng minh cấu hình hiện tại đã backup. Giá trị null/0 không được chuyển thành ngày 1970; mốc chưa có được ghi “Chưa có” hoặc “Không xác định”.

Sự kiện audit “bắt đầu” được ghi “Đã bắt đầu”, không khẳng định tác vụ cũ vẫn đang chạy. Cửa sổ audit nêu rõ giới hạn backend cung cấp và số bản ghi khả dụng; không phải toàn bộ lịch sử. Trang log rỗng không chứng minh chưa từng backup. UI không lọc bỏ tác vụ CLI/timer; không có tìm kiếm giả toàn kho.

Timer đặt thời điểm; service thực thi. Disabled/inactive không mặc định là lỗi kết nối; service chạy một lần rồi inactive có thể bình thường. Timestamp đã mất thì không tự xác minh một lần chạy lịch sử. Unit là phạm vi chung tài khoản, chưa chắc trỏ tới config đang xem. Máy tắt không thực hiện backup.

Schema đợt 1 chưa cung cấp kích thước snapshot, nên UI không dựng cột dung lượng. Không có biểu đồ CPU/RAM/dung lượng/tỷ lệ thành công giả; các thẻ và bảng hiện đủ diễn đạt dữ liệu thật.

## 5. Làm mới, lỗi và bảo vệ dữ liệu

- Làm mới thủ công chỉ đọc dữ liệu của trang đang mở; nút có spinner (biểu tượng đang tải) và bị khóa khi có yêu cầu đang xử lý, không xếp chồng các lần bấm.
- Mặc định tự làm mới 30 giây khi trang hiển thị. Dừng khi tab ẩn hoặc phiên hết hạn. Lỗi được giãn cách thử lại theo 60/120/240/300 giây; làm mới thành công đưa về 30 giây. Không có WebSocket hay số liệu realtime giả.
- Khi tải lần đầu, skeleton (khối chờ chưa có số liệu) hiển thị tĩnh. Báo cáo status HTTP 207 giữ phần dữ liệu có sẵn và hiện “Báo cáo một phần”.
- Lỗi 403/429/502/503/504, mất mạng hoặc JSON sai có thông báo phù hợp. Nếu giữ dữ liệu cùng trang đã đọc trước đó, gắn rõ **“Dữ liệu cũ”**, thời điểm lấy và lỗi hiện tại. Trang khác/phân trang chưa có kết quả không được gắn dữ liệu trang cũ thành kết quả mới.
- 401 hoặc hết hạn phiên dừng làm mới, hủy yêu cầu phía trình duyệt, xóa nội dung quản trị/chi tiết khỏi trang và yêu cầu đăng nhập lại. Tránh vòng chuyển hướng khi API báo 401 trước khi trang login kiểm tra phiên. Token không đưa vào localStorage, URL hoặc HTML ban đầu.
- Logout ở menu tài khoản gọi API thật có CSRF/Origin và thu hồi phiên SQLite. Chỉ xóa màn hình khi đã logout thành công hoặc server báo phiên không còn; lỗi logout hiện thông báo để thử lại.
- HTML và API có `Cache-Control: no-store`; pagehide xóa nội dung và kiểm tra lại phiên khi quay từ bộ nhớ trang của trình duyệt. CSP (chính sách bảo mật nội dung) chỉ cho script/style/font/icon cùng máy, không thêm unsafe-inline/unsafe-eval. Bootstrap checkbox/select đã được đổi sang SVG local thay cho data URI của mặc định.
- Log/đường dẫn dùng `textContent` hoặc text node, không đưa chuỗi API vào innerHTML. Modal dùng dialog gốc của trình duyệt, hỗ trợ Escape/focus. Sidebar trên màn nhỏ được chặn focus khi đóng. Hỗ trợ `prefers-reduced-motion` (ưu tiên giảm chuyển động của người dùng).

UI chỉ truy vấn. Cache/khóa đọc Restic như đợt 1 vẫn có thể phát sinh, không tạo snapshot hoặc audit backup mới. Quyền sở hữu/phạm vi dữ liệu tiếp tục do CLI kiểm tra, không có backend Python song song thay logic Bash.

## 6. Tự kiểm tra khi trình diễn

1. Chưa login, thử `/dashboard` phải về login; `/api/status` trả 401.
2. Login sai có thông báo; login đúng đến tổng quan, xem nguồn/kho thực tế và các cảnh báo, không mặc định timer đang bật.
3. Mở Snapshot: xem ID, mở chi tiết bằng bàn phím, Escape để đóng, sao chép ID đầy đủ và xem toast (thông báo ngắn). Số trang theo dữ liệu thật; demo chỉ hai snapshot thì nút trang sau bị khóa là đúng.
4. Mở Nhật ký: thấy cả configure/init/backup từ CLI; kiểm tra giới hạn cửa sổ. Mở chi tiết, xem mã và ID nếu có, không có raw stderr/detail nhạy cảm.
5. Mở Lịch: xem enabled/disabled riêng với active/inactive; không có nút bật/tắt. Không thay lịch để làm screenshot đẹp.
6. Thu cửa sổ xuống 390px, mở/đóng sidebar bằng nút/Escape, kiểm tra đường dẫn xuống dòng; quay lại 1366x768 để trình bày.
7. Bấm làm mới; nếu một thành phần lỗi, xem dữ liệu một phần/cũ đúng nhãn. Test tự động dùng fixture để tái hiện lỗi/quá hạn, không chỉnh log thật.
8. Đăng xuất rồi Back/refresh: không xem lại dữ liệu quản trị mà không xác thực. Restart server dùng lại settings cũ, không tạo lại admin.

## 7. Kiểm thử và ảnh giao diện

```bash
bash scripts/verify.sh
web/.venv/bin/python -m ruff check web
web/.venv/bin/python -m pytest -c web/pyproject.toml -m 'not browser' -q
web/.venv/bin/python -m pytest -c web/pyproject.toml -m browser -q
```

Test trình duyệt dùng **Chrome cài sẵn** và Playwright Python, không dùng profile cá nhân. Nếu không có Chrome, báo skip rõ; không nhận test HTTP là kiểm tra trực quan. Test chuẩn bị demo override HOME về thư mục tạm, không tạo dữ liệu trong home thật. Chi tiết kết quả và giới hạn ở [DASHBOARD-TEST-RESULTS.md](DASHBOARD-TEST-RESULTS.md).

Ảnh desktop dùng dữ liệu Restic thật của demo tạm, không phải nội dung fixture được đưa vào giao diện sản phẩm:

- [Tổng quan](screenshots/dashboard.png)
- [Snapshot](screenshots/snapshots.png)
- [Nhật ký](screenshots/audit.png)
- [Lịch sao lưu](screenshots/schedule.png)
- [Đăng nhập](screenshots/login.png)

Các ảnh `*-mobile.png` đi kèm cho cửa sổ 390x844. Ảnh không chứa mật khẩu/token; chỉ có dữ liệu giả và đường dẫn test. Không đưa SQLite, session, password hoặc kho demo vào Git để lưu bằng chứng.

## 8. Giới hạn và đợt sau

Trong phạm vi đợt 2 ban đầu: chỉ bốn trang đọc và quản lý phiên. Không có endpoint/nút Backup, Restore, sửa config, retention apply, đổi/bật/tắt timer, worker/hàng đợi, AI hoặc API key. Các tác vụ ghi đã được bổ sung ở đợt 3–5 theo tài liệu liên kết phía trên; AI vẫn ngoài phạm vi. Lõi Bash vẫn là nguồn nghiệp vụ, JSON vẫn là cấu hình backup duy nhất.

Kiểm tra trên Chrome không chứng minh mọi trình duyệt/hệ điều hành đều tương thích; không có kiểm thử timer thực, reboot vật lý hoặc HTTPS ở đợt này. Công cụ tạo workspace dưới home giúp bỏ phụ thuộc `/tmp`, nhưng mất mật khẩu Restic vẫn không khôi phục được. Bản sao cùng ổ không chống hỏng ổ; database đang chạy không thuộc phạm vi backup trực tiếp. Chưa triển khai public.
