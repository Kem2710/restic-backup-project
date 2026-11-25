# Chẩn đoán lần nghiệm thu Gemini thật — đợt 6

Ngày 24/11/2026, giờ Việt Nam (UTC+07:00). Đây là chẩn đoán sau bàn giao, không phải một lần gọi Gemini hoặc nghiệm thu dịch vụ thành công. [Hướng dẫn AI](WEB-AI.md), [báo cáo kiểm thử ban đầu](WEB-AI-TEST-RESULTS.md).

Lượt tiếp theo với key mới nhận HTTP 504: xem [đối chiếu deadline/SDK và công cụ kiểm tra độc lập](WEB-AI-TIMEOUT.md). Các trạng thái dưới đây được ghi tại từng thời điểm, không phải cùng một lần gọi.

## Trạng thái đã xác minh trên máy

Job `29b6e26c-5f2d-444d-a277-3ca02c4a67ed`; analysis `d1cfe28e-de48-47b7-aef2-484a894b5df5`. Đọc SQLite bằng `mode=ro` và `PRAGMA query_only=ON`, chỉ chọn trường vòng đời; không tạo đối tượng Database của ứng dụng trên runtime thật. [Bản ghi chẩn đoán đã lọc](test-output/stage6-diagnosis-runtime.json).

| Trường | Giá trị thật |
|---|---|
| `state` trong SQLite | `running` |
| `created_at` | 24/11/2026 15:32:08 |
| `deadline_at` | 24/11/2026 15:32:54 |
| Mốc UI suy ra gián đoạn | Sau 15:33:24, tức deadline cộng 30 giây |
| `finished_at`, `error_code` | Đều `NULL` |
| Kết quả được lưu | Không có |
| Provider/model đã lưu | `gemini` / `gemini-3.8-flash` |
| Prompt | `restic-incidents-v1` |
| `retry_of` | Rỗng; lần đầu |
| Job gốc | `retention_preview`, `succeeded`, CLI `0` |

Schema không có cột `started_at` riêng cho analysis: `created_at` là lúc nhận/lưu lượt trước khi gọi provider, không chứng minh Google đã nhận request. UI dùng `finished_at` cho thời điểm phân tích nên hiện “Chưa có”. `data()` suy ra `interrupted` khi bản ghi running quá hạn; GET không ghi trạng thái này trở lại DB.

File settings hiện có `allow_ai_analysis=true`, `ai_model=gemini-3.8-flash`; các giới hạn AI không khai báo riêng, mặc định code là 45 giây, 16384 byte đầu vào, 24576 byte đầu ra, 2048 token, một lượt đồng thời và sáu lượt/giờ. Chênh lệch deadline với created là 46 giây, khớp cách đặt deadline bằng timeout 45 giây cộng một. Không còn tiến trình để đối chiếu toàn bộ cấu hình đã nạp trong bộ nhớ lúc gọi.

Chỉ kiểm tra metadata (thông tin thuộc tính) của key: file thường, không symlink, quyền `600`, UID `1000` đúng tài khoản, một liên kết, kích thước 54 byte; đường dẫn chuẩn, ngoài project/Git/nguồn/kho/state/runtime. **Không đọc nội dung key**, không kiểm tra key với Google; metadata đúng không chứng minh key/model/quota hợp lệ.

Lần kiểm tra tiến trình đầu thấy cổng 8000 do PID `2320686` giữ, khởi động 15:29:54; PID Python `2320848` khởi động 15:30:07. PID thứ hai chưa kịp xác nhận argv/settings nên không nhận là worker đã được chứng minh. Ở các lần kiểm tra tiếp theo cả hai PID không còn, cổng 8000 trống; không đọc lại được `/proc` của chúng. Không dừng hoặc gửi signal tới hai tiến trình này. Không có file `.log` trong runtime demo; tìm journal người dùng trong khoảng liên quan không có mục khớp PID/job. Không lấy lịch sử shell, terminal đầu vào hoặc nội dung key để tìm lỗi.

## Kết luận và phần chưa biết

**Đã xác minh:** đây là bản ghi DB còn running nhưng UI diễn giải mất kết quả; không phải một lỗi timeout/SDK/cancellation đã được lưu thành trạng thái cuối. Không có bằng chứng Gemini đã xử lý, trả kết quả hoặc tính phí; cũng không thể chứng minh chưa tính phí.

| Khả năng | Bằng chứng và giới hạn |
|---|---|
| Timeout SDK hoặc timeout ứng dụng | Code phải ghi `failed/timeout` khi lưu DB thành công. Bản ghi hiện tại không có mã này; chưa thể khẳng định timeout hoặc loại trừ timeout kèm lỗi lưu |
| Hủy coroutine, có thể do vòng đời HTTP | Code phải ghi `interrupted` và thời điểm kết thúc khi lưu thành công. Không có dấu vết này; chưa chứng minh chuyển trang/ngắt kết nối đã hủy coroutine. Không đồng nhất disconnect với cancellation |
| Server restart/crash hoặc bị kết thúc cứng | Có thể để lại running. Hai PID biến mất trong quá trình kiểm tra sau đó, nhưng không có log chứng minh server nào chết lúc 15:32 hoặc lý do; lần biến mất sau đó không giải thích được lỗi trước đó |
| Exception SDK/kiểm tra kết quả | Được ánh xạ thành mã an toàn rồi lưu failed nếu DB hoạt động. Không có log cũ để xác định loại exception thực tế |
| Lỗi khi commit trạng thái cuối | Một đường code có thể để lại đúng hình dạng running/NULL đã thấy. Kiểm thử mới tái hiện bằng lỗi giao dịch được chèn trên DB tạm; **chưa có bằng chứng DB thật đã gặp lỗi này** |

Không kết luận sai key, sai model, quota hay timeout từ thông báo chung trên UI. Không tăng timeout, đổi model hoặc nới schema để thử vận may.

## Thay đổi tối thiểu và kiểm thử

- Thêm `web/app/services/ai_diagnostics.py`: log `AI_DIAGNOSTIC` với thời điểm UTC, PID, analysis UUID, giai đoạn, thời lượng tính bằng đồng hồ đơn điệu, mã lỗi đóng, loại exception theo danh sách cho phép và HTTP status SDK nếu có. Không payload, header, key, đường dẫn, nội dung model hoặc `str/repr(exception)`/traceback.
- `main.py` ghi mốc `server_started/server_stopped`. Đây là log khởi động/dừng vòng đời ứng dụng, không phải bằng chứng chắc chắn về nguyên nhân OS kill; kết thúc cứng có thể không có mốc stopped.
- `ai_provider.py` giữ lỗi timeout/HTTP của SDK, bổ sung loại exception an toàn; chỉ lỗi vận chuyển HTTP được gọi là `network`. Exception không xác định trước dùng `provider_unavailable`, tránh khẳng định nhầm lỗi mạng.
- `ai_analysis.py` ghi các mốc trước/sau provider, kiểm tra kết quả và commit. Tách commit khỏi khối xử lý lỗi provider: lỗi commit không bị coi là lỗi Gemini rồi thử ghi kết thúc lần hai. Chỉ phát `finish_committed` sau khi giao dịch thực sự commit. Lỗi lưu trả HTTP `503`, mã `ai_persistence_failed`, nội dung an toàn; không nhận là thành công, không gọi lại Gemini và không sửa giả trạng thái DB khi DB không ghi được.
- `test_ai.py` bổ sung tám ca: lỗi commit, bốn kiểu lỗi SDK, timeout ứng dụng, task cancellation và exception không dự kiến/danh sách log. Lỗi commit được chèn vào giao dịch thật trên SQLite tạm; kiểm tra HTTP 503, không lộ secret, còn running và không lặp provider. Mọi provider/SDK trong ca này là giả.

Kết quả sau sửa cuối: **63/63 ca đạt, 28,10 giây**, gồm 37 ca AI, AI/Restic thật trên dữ liệu tạm, xác thực, trang và HTTP loopback; SDK/provider Gemini đều giả. [Log nhóm nghiệm thu chẩn đoán](test-output/stage6-diagnosis-tests.log). Ruff đạt, **56 file Python** đúng định dạng, `pip check` không có dependency lỗi: [log chất lượng](test-output/stage6-diagnosis-quality.log). Lượt đầy đủ 169 ca và Bash 46 nhóm trong báo cáo ban đầu là **bằng chứng lịch sử trước bản vá chẩn đoán**, không nhận là vừa chạy lại. Không sửa Bash, không chạy lại Chrome hoặc chụp ảnh giao diện trong lượt này.

Trước lượt cuối có 37 ca AI đạt và 26 ca hồi quy đạt riêng. Một lượt nhóm sau đó có 62 đạt/1 lỗi do fixture chèn lỗi vào sessionmaker đọc đối chiếu, thay vì sessionmaker của HTTP lifespan dù cùng file DB. Đã sửa fixture để tác động đúng giao dịch cần kiểm tra, giữ nguyên kiểm tra HTTP 503/DB running/không lặp provider; ca riêng đạt trước khi chạy lại cả nhóm 63 ca cuối. Không cộng các lượt này thành số ca nghiệm thu mới.

Một lượt pytest ban đầu trong sandbox bị chặn trước khi có kết quả, file log rỗng; đã xác minh và dừng đúng PID test `2331871` của lượt này (SIGINT không thoát, sau đó SIGTERM, mã kết thúc 143). Không tính lượt đó là đạt. Các lượt có kết quả chạy ngoài sandbox, nối tiếp, với runtime riêng và SDK giả; không dùng key thật.

## Khởi động lại đúng web, giữ demo cũ

Các bước dưới dành cho người quản trị tự thực hiện; lượt chẩn đoán không chạy server hoặc gửi AI thay bạn. Không cần migration, tạo admin, tạo lại demo hoặc cài dependency mới.

1. Kiểm tra trước, vì tiến trình có thể đã thay đổi sau thời điểm báo cáo:

   ```bash
   ss -ltnp '( sport = :8000 )'
   ps -eo pid,ppid,lstart,args | rg '[p]ython.*app.manage (serve|worker)|[u]vicorn'
   ```

   Nếu đang có web dùng cổng 8000, đối chiếu đúng terminal đã chạy `app.manage serve` rồi Ctrl+C tại terminal đó, đợi thoát. Không dùng `killall`, `pkill python` hoặc kill PID lịch sử trong báo cáo. Không dừng worker chỉ để nạp bản vá AI; code mới chạy ở web. Nếu cổng trống, khởi động một web.

2. Chạy web cũ với log riêng quyền hạn chế, giữ nguyên settings:

   ```bash
   cd /home/tranvanvu/restic-backup-project
   export PYTHONPATH="$PWD/web"
   export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
   test -f "$BACKUPWEB_SETTINGS"
   umask 077
   ai_diag_dir=$(mktemp -d /tmp/backupctl-ai-diagnostic.XXXXXX)
   printf 'Thư mục log riêng: %s\n' "$ai_diag_dir"
   web/.venv/bin/python -m app.manage serve > "$ai_diag_dir/web.log" 2>&1
   ```

   Terminal này giữ foreground (chạy trực tiếp cho đến khi Ctrl+C). Từ terminal khác, xem riêng mốc chẩn đoán an toàn bằng đường dẫn vừa in:

   ```bash
   rg 'AI_DIAGNOSTIC ' /tmp/backupctl-ai-diagnostic.XXXXXX/web.log
   ```

   Thay `XXXXXX` bằng thư mục thực. Không bật debug HTTP/SDK, không in settings hoặc key. Log đầy đủ có thể chứa thông tin vận hành khác của ứng dụng; chỉ chia sẻ các dòng `AI_DIAGNOSTIC` khi cần chẩn đoán.

## Một lần gửi lại có kiểm soát

1. Xác nhận log web mới có `server_started`, cổng 8000 chỉ có một web. Không thay timeout/model/schema. Đăng nhập bằng Vu hiện có.
2. Mở lại analysis cũ bằng GET, rồi **Xem trước và xác nhận gửi lại**. Kiểm tra đúng job, model và dữ liệu đã lọc; giữ cảnh báo lần trước có thể đã tính phí.
3. Chỉ khi chủ động chấp nhận một lần gọi mới, nhấn **Gửi phân tích** một lần, giữ tab mở, không chuyển trang/refresh/restart trong khi đang chờ. Đây là bước người dùng quyết định; lượt chẩn đoán không thực hiện nó.
4. Lưu ID analysis mới từ URL, đối chiếu cùng ID trong log. Bình thường sẽ có `reserved → provider_started → provider_returned → output_validated → finish_started → finish_committed`. Khi lỗi SDK, `provider_failed` kèm mã/loại lỗi; `application_timeout` chỉ timeout ngoài SDK; `cancelled` chỉ hủy coroutine; `finish_failed` chỉ lỗi lưu trạng thái. Mốc `finish_committed` cùng GET/DB trạng thái cuối mới là bằng chứng lưu kết quả; log `provider_started` không chứng minh Google đã nhận request.
5. Nếu không nhận kết quả, chỉ mở **phân tích đã lưu** hoặc Làm mới bằng GET; không nhấn gửi mới lần nữa. Thu thập các dòng an toàn của ID mới. Không tự retry và không sửa analysis cũ bằng SQL.

POST retry đã xác nhận có cơ chế `expire()` sẵn từ đợt 6: nó có thể đổi các bản ghi running đã quá hạn thành interrupted trong giao dịch, gồm analysis cũ. Đây là hành vi của lần gửi do người dùng xác nhận sau này; **lượt chẩn đoán chỉ đọc, chưa thực hiện chuyển trạng thái này**. Không cần sửa DB bằng tay để mở khóa gửi lại.

Nghiệm thu Gemini thật chỉ đạt khi lượt người dùng xác nhận có kết quả hợp lệ được lưu, nhãn Gemini/model thật và nội dung dẫn đúng bằng chứng, giữ `possible_causes` rỗng cho job thành công. HTTP 200 nhưng analysis failed không phải nghiệm thu thành công. Nếu tiếp tục lỗi, dừng ở bằng chứng mới, không lặp gọi tính phí để đoán nguyên nhân.

## Bổ sung: lần 503 và lần 403 sau khi người dùng thử lại

Đọc lại DB bằng `mode=ro` và các dòng `AI_DIAGNOSTIC` đã lọc trong `/tmp/backupctl-ai-diagnostic.3mrfZ5/web.log`, ngày 24/11/2026:

| Analysis | Giờ Việt Nam | Kết quả SDK | Kết quả DB |
|---|---|---|---|
| `64804ad9-28f7-4f1d-a470-9d182b1ca3ba` | 16:10:35 | `ServerError`, HTTP 503, 1937 ms | `failed/provider_unavailable`, đã commit |
| `cea83510-e3e4-4b1f-be05-9d6f96320dd6` | 16:35:59 | `ClientError`, HTTP 403, 489 ms | `failed/key_rejected`, đã commit |

Đây là hai lần gửi khác nhau. Lần mới không phải lỗi 503 đang lặp lại. Analysis đầu tiên `d1cfe28e-…` hiện đã được cơ chế expire đánh dấu interrupted khi người dùng gửi lần tiếp theo; lượt chẩn đoán không sửa nó. Key vẫn là file thường quyền 600, đúng chủ sở hữu, một liên kết; không đọc nội dung key. Kiểm tra cổng 8000 ở lượt này thấy trống; không khởi động hay dừng web thay người dùng.

Theo code, chỉ tới `provider_started` sau khi đọc/kiểm tra file key và lưu lượt thành công. Vì vậy đã qua bước đọc key ở máy chủ. Key dùng để xác thực; bằng chứng tác vụ mới là dữ liệu Gemini phân tích. `403` được code ánh xạ chung thành `key_rejected`; mã này **không chứng minh chuỗi key sai**. Log không lưu ErrorInfo/reason hoặc message thô của Google nên chưa phân biệt được nguyên nhân cụ thể trong nhóm key/quyền/project.

Làm theo thứ tự, chưa gửi lại từ dashboard trong khi kiểm tra:

1. Mở [API Keys](https://aistudio.google.com/apikey), đối chiếu đúng key đang dùng **tại máy của bạn** và project đi kèm. Không gửi giá trị key vào chat.
2. Mở project tương ứng trong AI Studio. Nếu có `Verification needed`, `Restricted`, `Free tier unavailable` hoặc `Payment needed`, xử lý đúng mục đó trước. Tạo key khác trong cùng project không giải quyết giới hạn free tier ở cấp project. Không tự bật thanh toán chỉ để thử. [Hướng dẫn project bị giới hạn](https://aistudio.google.com/docs/troubleshooting#project-unavailable).
3. Kiểm tra đúng project đã bật [Generative Language API](https://console.cloud.google.com/apis/library/generativelanguage.googleapis.com). Ứng dụng dùng Gemini Developer API, endpoint `generativelanguage.googleapis.com`, không phải Vertex AI.
4. Trong [Credentials](https://console.cloud.google.com/apis/credentials), kiểm tra key bị chặn/thu hồi, API restrictions (giới hạn API) và application restrictions (giới hạn ứng dụng gọi). Key phải cho phép Gemini API. Nếu đang giới hạn theo website, đối chiếu lại vì request được gửi từ backend Python; khi dùng IP restriction cần IP công khai đi ra của máy chủ, không phải `127.0.0.1`. Không gỡ toàn bộ giới hạn để thử. [Quản lý giới hạn key](https://aistudio.google.com/docs/api-key#restricting-keys).
5. Chỉ thay key khi có bằng chứng key bị chặn/thu hồi hoặc không phù hợp. Khi cần, tạo file riêng mới theo phần tạo key trong [WEB-AI.md](WEB-AI.md), dùng tên file mới để giữ cơ chế không ghi đè; tự cập nhật `ai_key_file` rồi khởi động lại đúng web. Không dán key vào settings, lệnh curl hoặc biến môi trường. Nếu chỉ sửa quyền của cùng key phía Google, không cần đổi file/settings.
6. Sau khi đã xử lý mục được xác định, chạy một web theo hướng dẫn ở trên và gửi lại từ **analysis mới nhất** `cea83510-…` đúng một lần. Giữ model/timeout/schema, không gửi trực tiếp bằng curl ngoài sổ yêu cầu. Nếu còn 403, dừng và cung cấp tên trạng thái project/key cùng các dòng `AI_DIAGNOSTIC` an toàn; không cung cấp toàn bộ log hoặc key.

[Google phân biệt lỗi 503 có thể thử lại và lỗi client 403 không nên retry khi chưa sửa nguyên nhân](https://aistudio.google.com/docs/troubleshooting#retry-strategy). Chưa xác minh được trạng thái tài khoản/project trên Google vì chưa có quyền truy cập vào tài khoản của người dùng. Lượt này chỉ đọc dữ liệu trên máy và cập nhật hướng dẫn; không gọi Gemini, không sửa code, settings hoặc DB và không chạy lại bộ test ứng dụng.
