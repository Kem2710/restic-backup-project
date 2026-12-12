# AI hỗ trợ phân tích sự cố — đợt 6

**Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.**

**Thiết kế và triển khai hệ thống sao lưu và khôi phục tự động trên Ubuntu Linux sử dụng Restic.**

AI là trí tuệ nhân tạo hỗ trợ diễn giải bằng chứng của tác vụ đã kết thúc. Đây không phải chatbot hoặc bộ vận hành tự động. Bash/Restic và worker (tiến trình chạy tác vụ) sao lưu vẫn xử lý nghiệp vụ; AI không thực thi lệnh, sửa quyền/chính sách/lịch, chạy lại tác vụ, xóa snapshot hoặc mở khóa kho. Gemini là dịch vụ AI bên ngoài; chỉ POST có xác nhận mới có thể gọi dịch vụ.

Nếu UI báo mất kết quả/gián đoạn, xem [chẩn đoán vòng đời, log an toàn và một lần gửi lại có kiểm soát](WEB-AI-DIAGNOSIS.md). Bản ghi DB còn running quá hạn khác với lỗi interrupted đã được commit; không kết luận lỗi Gemini từ thông báo UI chung.

Với HTTP 504 hoặc cần tách request tối thiểu khỏi phân tích có schema, xem [timeout SDK, deadline dịch vụ và công cụ CLI do bạn chủ động chạy](WEB-AI-TIMEOUT.md). Công cụ có thể gọi API thật và tính phí, không tự chạy khi mở web.

Nếu probe đã trả text nhưng dashboard báo từ chối, xem [đối chiếu request GenerateContent, log reason/field đã lọc và restart web với log riêng](WEB-AI-REQUEST-DIAGNOSIS.md). Không suy nguyên nhân từ thông báo UI chung.

Với HTTP 400 INVALID_ARGUMENT đã có log nhưng field_paths rỗng, xem [đối chiếu schema, fingerprint từng analysis và một phép thử tổng hợp đúng dashboard](WEB-AI-SCHEMA-DIAGNOSIS.md). Công cụ mới vẫn giữ structured output và validation backend, không tự chạy API.

Sau kết quả probe thật schema_complexity, đã triển khai [schema provider gọn và kiểm thử backend](WEB-AI-PROVIDER-SCHEMA.md). Đây là bản vá hiện tại; nghiệm thu Google thật vẫn cần lần gọi do người dùng xác nhận.

## Dữ liệu thực sự có sẵn

Đọc kiểm tra SQLite đang dùng bằng chế độ chỉ đọc trước triển khai: schema 5, các tác vụ cũ chỉ có summary (tóm tắt), mã thoát và diagnostics (chẩn đoán) như số byte stdout/stderr, cờ có summary hoặc vượt ngưỡng. `raw_output_stored=false`: không có log thô để đọc lại. Không sửa lịch sử hoặc dựng thêm lỗi cho những tác vụ này.

Tác vụ mới có thể bổ sung hai tín hiệu đóng: `source_permission_denied`, `source_entry_missing`. Bộ thu đọc JSON lỗi có giới hạn trên stdout/stderr; với Restic 0.18.1, kiểm tra `message_type=error`, giai đoạn archival/scan, và toàn bộ `error.message` phải khớp chính xác thao tác + đúng `item` + lý do hệ thống cho phép. Không chỉ tìm chữ lỗi ở cuối tên file. Chỉ mã tín hiệu được lưu, không lưu `item`, đường dẫn hoặc message. Mỗi kênh có bộ đệm một dòng tối đa 64 KiB, bỏ dòng quá lớn và vẫn đọc hết pipe. Summary trên stderr không được dùng để xác nhận backup thành công.

Tín hiệu là bằng chứng đã quan sát trong một lần chạy, không tự chứng minh nguyên nhân gốc. Chỉ mã thoát, mã chẩn đoán suy từ CLI hoặc số byte stderr không đủ để kết luận sai mật khẩu, hỏng kho hay lỗi quyền. Trường hợp ít dữ liệu luôn ghi rõ **Chưa đủ dữ liệu để xác định nguyên nhân**. Tác vụ thành công chỉ được tóm tắt/đánh giá bằng chứng, không tạo sự cố giả.

## Bằng chứng gửi ra ngoài và dữ liệu lưu

Bộ dựng bằng chứng dùng danh sách trường cho phép, không nhận đoạn log tự nhập từ browser:

- Loại tác vụ, trạng thái, mã thoát, thời điểm và chế độ chạy hợp lệ.
- Một số bộ đếm số nguyên/bool từ summary và diagnostics; hai tín hiệu đóng ở trên nếu có.
- Chỉ mã chẩn đoán hệ thống thuộc danh sách đóng. Mã này được ghi là hệ thống đã báo, không tự coi là nguyên nhân đã xác minh.
- Audit end (sự kiện kết thúc trong nhật ký đối chiếu) phải khớp chính xác correlation ID (mã tương quan), action (loại thao tác), config/kho và mã thoát của đúng job. Chỉ lấy kết quả/mã thoát đóng, không gửi detail, hostname hoặc đường dẫn. Audit thiếu, trùng hoặc xoay vòng mất bằng chứng được nêu rõ.

Mỗi sự kiện có mã E1, E2… Không gửi ID job đầy đủ, tên người dùng, nguồn/kho/config/target, tên file, nội dung file sao lưu, password, API key, session token, toàn bộ settings hoặc toàn bộ nhật ký. Trường lạ, chuỗi tùy ý và log có prompt injection (chỉ dẫn độc hại nhúng trong dữ liệu) bị bỏ từ đầu; không dùng cách che một vài chuỗi rồi gửi phần log còn lại. Prompt hệ thống cũng yêu cầu coi dữ liệu là dữ liệu, không phải chỉ dẫn.

Màn hình xác nhận mặc định thu gọn **Xem dữ liệu gửi**. Đối tượng xem trước gồm model, bằng chứng, chỉ dẫn hệ thống, schema đầu ra, giới hạn token và cờ không dùng tool. Fingerprint là dấu vân tay SHA-256 của toàn bộ đối tượng này, phiên bản prompt và lần gửi lại nếu có. POST chỉ nhận fingerprint và ID lần trước khi người dùng chủ động gửi lại; server dựng lại dữ liệu, so sánh rồi mới gọi. Nếu bằng chứng/model/prompt/schema/giới hạn đổi, phải xem trước lại. API key chỉ là thông tin xác thực của SDK, không có trong đối tượng xem trước hoặc đối tượng lưu.

Schema 6 (phiên bản cấu trúc SQLite) bổ sung `ai_state` và `ai_analyses` cùng chỉ mục, không đổi/drop/recreate bảng cũ. Lưu người yêu cầu, job liên quan, provider, model, phiên bản prompt, fingerprint, dữ liệu/yêu cầu đã lọc, thời điểm, trạng thái và kết quả hợp lệ hoặc mã lỗi an toàn. Kết quả không hợp lệ và lỗi SDK thô không được lưu. Không sao chép cấu hình backup vào DB. Admin, session, rate-limit đăng nhập và toàn bộ jobs được giữ nguyên; migration chạy lại an toàn.

## Kết quả có cấu trúc và giới hạn nội dung

SDK yêu cầu structured output (đầu ra JSON theo schema); backend kiểm tra lại bằng Pydantic:

Schema gửi Gemini được dựng riêng bằng `provider_result_schema()`: giữ kiểu/trường/required/enum và additionalProperties=false, chuyển bounds mảng/chuỗi sang mô tả để giảm độ phức tạp grammar. `AnalysisResult` vẫn cưỡng chế toàn bộ giới hạn cũ, mã bằng chứng và quy tắc nghiệp vụ. Không đổi hình dạng kết quả hoặc bổ sung dữ liệu thiếu để ép hợp lệ.

1. Tóm tắt ngắn.
2. Các quan sát có mã bằng chứng.
3. Nguyên nhân có thể, tách biệt với sự kiện đã xác minh.
4. Các bước kiểm tra gồm mục đích, điều cần quan sát và mã bằng chứng.
5. Giới hạn và dữ liệu thiếu; cờ chưa đủ bằng chứng.

Mọi mã E được trả về phải thực sự tồn tại trong đầu vào. Không nhận field lạ, xác suất tự đặt hoặc lệnh tự do. Bước kiểm tra chọn từ danh sách đóng như đọc lại job/audit, kiểm tra quyền đọc nguồn, ổ đĩa, hoạt động kho hoặc file thông tin xác thực **tại máy chủ**; không có nút thực thi và không chèn đường dẫn chưa xác minh. Có kiểm tra từ chối chuỗi key, mẫu chỉ dẫn nguy hiểm, đường dẫn/lệnh hoặc tỷ lệ phần trăm trong đầu ra. Đây là kiểm tra bảo thủ, có thể từ chối cả nội dung được model định trích dẫn để cảnh báo.

Khi thiếu bằng chứng, không cho nhận danh sách nguyên nhân cụ thể; với tác vụ thành công, danh sách nguyên nhân phải rỗng. **Schema và mã tham chiếu hợp lệ không bảo đảm nội dung đúng**: model vẫn có thể diễn giải sai một bằng chứng có thật. Trang kết quả giữ nhãn “AI hỗ trợ — cần đối chiếu bằng chứng”, hiển thị sự kiện từ server riêng với diễn giải/giả thuyết AI và không có độ tin cậy tự đặt. HTML do model tạo chỉ hiển thị thành text, giữ CSP (chính sách an toàn nội dung) hiện có.

## SDK và model

Dùng SDK (bộ thư viện phát triển) Python chính thức **google-genai 3.9.0**, khóa phiên bản cùng dependency trong `web/requirements.lock`. Dùng Gemini Developer API `v1`, `client.aio.models.generate_content`, endpoint cố định của Google, JSON Schema/Pydantic và giới hạn token. Không dùng tool, function calling tự động, Interactions lưu hội thoại, upload file, SFTP, MCP hoặc framework agent. Kiểm thử tương thích SDK dùng transport giả; chưa xác nhận thành công với Gemini thật sau nâng cấp.

Model (mô hình AI) **không có mặc định tự chọn**: `ai_model=""`, người quản trị chọn model cụ thể phía server. Khi tra cứu ngày 24/11/2026, [danh mục chính thức](https://ai.google.dev/gemini-api/docs/models) ghi `gemini-3.8-flash` là Stable; đây là ví dụ cấu hình trong tài liệu, không phải model hardcode trong code. Kiểm tra model còn khả dụng và có structured output trong tài khoản của bạn trước lần gọi thật. Không dùng alias tự đổi hoặc model preview chỉ vì trông mới hơn. Nếu model không khả dụng, hiển thị lỗi và không tự thay model.

Nguồn đối chiếu: [SDK chính thức](https://googleapis.github.io/python-genai/), [gói SDK](https://pypi.org/project/google-genai/3.9.0/), [structured output](https://ai.google.dev/gemini-api/docs/structured-output), [quản lý API key](https://ai.google.dev/gemini-api/docs/api-key), [JSON lỗi Restic 0.18.1](https://github.com/restic/restic/blob/v0.18.1/internal/ui/backup/json.go). Không sửa nội dung giấy phép/tài liệu của các thư viện.

## Nâng cấp demo/admin hiện có

Các lệnh này dành cho bạn chủ động chạy; **chưa được chạy trên runtime đang dùng khi phát triển**. Không tạo lại demo, `init-db`, `create-admin`, không xóa DB hoặc thu hồi session. Dừng web/worker cũ, đợi worker thoát; đối chiếu job bị gián đoạn theo [WEB-JOBS.md](WEB-JOBS.md).

Terminal 1:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
web/.venv/bin/python -m pip install --no-cache-dir -r web/requirements.lock
web/.venv/bin/python -m pip check
umask 077
db_backup_dir=$(mktemp -d "$HOME/backupctl-web-db-backup.XXXXXX")
web/.venv/bin/python -m app.manage backup-db --output "$db_backup_dir/auth-before-stage6.sqlite3"
```

Chỉ khi sao lưu thành công mới chạy:

```bash
web/.venv/bin/python -m app.manage migrate-db
```

`backup-db` dùng sao lưu SQLite nhất quán, file 600 và không ghi đè, không `cp` DB đang mở. Giữ bản sao riêng ngoài project/Git vì có dữ liệu xác thực. `migrate-db` thêm schema 6; không tự nâng khi chạy server. Không hạ code/schema để hoàn nguyên bằng cách xóa bảng; phục hồi DB chỉ khi đã dừng web/worker và hiểu dữ liệu sẽ trở về thời điểm bản sao.

### Tự tạo file key, không đưa vào chat

Tạo key trong [Google AI Studio](https://aistudio.google.com/apikey), kiểm tra quyền/quota theo tài liệu Google. **Không gửi key vào cuộc trò chuyện**, không truyền key qua đối số lệnh, URL, biến môi trường, settings hoặc shell history. Script dưới yêu cầu nhập kín trong terminal, tạo file mới quyền 600 và không ghi đè file có sẵn:

```bash
web/.venv/bin/python - <<'PY'
import getpass
import os
import warnings
from pathlib import Path

folder = Path.home() / ".config/backupctl-ai"
folder.mkdir(mode=0o700, parents=True, exist_ok=True)
key_file = folder / "gemini.key"
with warnings.catch_warnings():
    warnings.simplefilter("error", getpass.GetPassWarning)
    key = getpass.getpass("Dán API key (nhập kín): ").strip()
if not 20 <= len(key) <= 512 or any(c.isspace() for c in key):
    raise SystemExit("Key không có định dạng phù hợp; chưa ghi file.")
fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "w") as stream:
    stream.write(key + "\n")
print("Đã tạo file key riêng, không in nội dung key.")
PY
```

Chỉ dùng ví dụ vị trí này nếu nó nằm **ngoài project/cây Git, nguồn/kho sao lưu, state backup và runtime web**. Nếu nguồn là cả home thì chọn một thư mục riêng thuộc bạn ngoài nguồn đó, sửa vị trí script và setting tương ứng. Backend từ chối symlink (liên kết tượng trưng), hardlink (liên kết cứng), file không thuộc UID hiện tại, file không thường, quyền khác 400/600 hoặc key quá lớn/không hợp lệ. Không tự sửa quyền hoặc đổi key của bạn. Key được đọc hữu hạn khi kiểm tra/gửi, không đưa vào môi trường subprocess Bash.

### Settings mới và cách bật

Mở **file settings cũ đang dùng**, bổ sung trường cần thiết, giữ nguyên mọi giá trị khác. Ví dụ dưới là **phần bổ sung**, không phải toàn bộ JSON để ghi đè:

```json
{
  "allow_ai_analysis": true,
  "ai_key_file": "/home/tranvanvu/.config/backupctl-ai/gemini.key",
  "ai_model": "gemini-3.8-flash"
}
```

| Trường | Mặc định | Giới hạn/ý nghĩa |
|---|---|---|
| `allow_ai_analysis` | `false` | Quyền riêng; backup/restore/quản trị không cấp quyền AI |
| `ai_key_file` | `null` | Đường dẫn tuyệt đối tới file riêng, không phải nội dung key |
| `ai_model` | `""` | Chưa cấu hình model; không tự fallback |
| `ai_timeout_seconds` | 45 | 1–120 giây cho một lần gọi |
| `ai_input_limit_bytes` | 16384 | 4096–32768 byte, gồm bằng chứng/chỉ dẫn/schema/cấu hình yêu cầu logic |
| `ai_output_limit_bytes` | 24576 | 4096–65536 byte kết quả JSON được nhận |
| `ai_max_output_tokens` | 2048 | 256–4096 token, đơn vị văn bản của model |
| `ai_concurrency` | 1 | 1–2 lượt đang xử lý trong cùng DB |
| `ai_requests_per_hour` | 6 | 1–60 lượt được nhận trong một giờ, lưu bền qua restart |

Không có setting để chọn provider giả, endpoint tùy ý hoặc tool. Provider giả chỉ được gắn trong test. HTTP client không tự lấy proxy hoặc key từ biến môi trường; kết nối TLS tới endpoint Google cố định. Mạng cần proxy riêng hoặc TLS đặc thù chưa được nghiệm thu.

Terminal 1:

```bash
web/.venv/bin/python -m app.manage serve
```

Terminal 2 dùng cùng settings cho tác vụ sao lưu/khôi phục/bảo trì thông thường:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
web/.venv/bin/python -m app.manage worker
```

Đăng nhập bằng **Vu** và mật khẩu cũ tại origin trong settings, thường `http://127.0.0.1:8000/login`. Không tạo admin mới. Khởi động lại web/worker sau thay settings. AI không cần chiếm worker, nhưng worker vẫn cần chạy cho backup/restore/check. Không cài service mới, không sửa timer và không tự bật quyền AI trên runtime của bạn.

## Luồng sử dụng và xử lý lỗi

1. Mở **Tác vụ → Xem chi tiết → Trợ lý phân tích sự cố**. Tác vụ đang chạy có giải thích vì sao chưa phân tích được. Tác vụ đã kết thúc có **Phân tích bằng AI**, hoặc **Xem phân tích đã lưu** nếu đã có kết quả.
2. Trang rộng **Phân tích sự cố** cho xem loại/ID rút gọn/trạng thái/thời điểm, provider/model và thông báo gửi ra dịch vụ ngoài. Mở **Xem dữ liệu gửi** nếu muốn kiểm tra. Có **Quay lại** và **Gửi phân tích**.
3. Chỉ nhấn Gửi khi đã đồng ý. Spinner phản ánh request thực đang chờ, không có phần trăm/giai đoạn giả hoặc chữ đang gõ. Giữ trang mở để nhận kết quả; không hứa đóng trang luôn tiếp tục được. Nếu mất kết nối, kiểm tra kết quả đã lưu trước khi tạo lần gọi mới.
4. Kết quả chia tóm tắt, bằng chứng hệ thống, diễn giải AI, nguyên nhân có thể, bước kiểm tra và giới hạn. Mã E dẫn đến đúng bằng chứng đầu vào. Có sao chép tóm tắt; model/provider/thời điểm và thông tin kỹ thuật mở rộng. Không có nút chạy lệnh.
5. Với phân tích đang chờ dịch vụ, trang đã lưu hiển thị trạng thái thật và cho làm mới bằng GET. Mở trang/làm mới/polling không gọi provider. Trang AI không tự làm mới form xác nhận.
6. Lỗi thiếu/sai key, model, mất mạng, timeout, quota hoặc phản hồi không hợp lệ có thông báo an toàn. Không hiện traceback, secret hoặc lỗi SDK thô. Job gốc giữ nguyên.
7. Gửi lặp cùng key trả cùng lượt. Khác key nhưng cùng job và bản xác nhận cũng dùng lại lượt cũ, kể cả đã lỗi. **Không tự retry** trong SDK hoặc ứng dụng. Muốn thử lại, chọn **Xem trước và xác nhận gửi lại**: đây là lượt mới có liên kết lần trước, fingerprint mới và cảnh báo có thể đã tính phí. Double-click trên lần xác nhận mới vẫn chỉ tạo một lượt.
8. Nếu bằng chứng/model hiện tại khác, kết quả cũ vẫn xem được với cảnh báo; chỉ gửi mới sau preview mới. AI bị tắt hoặc mất key không xóa kết quả đã lưu.

Sổ yêu cầu AI giữ trạng thái trước khi gọi dịch vụ. Giao dịch SQLite ngắn dùng `ai_state`, không giữ khóa cấu hình/kho hoặc lease worker trong khi chờ Gemini. HTTP POST xử lý bất đồng bộ trong server, không cần Redis/Celery. Hết thời hạn hoặc hủy xử lý được ghi lỗi/gián đoạn; crash có thể để bản ghi running. GET chỉ diễn giải nó là mất kết quả khi quá deadline cộng 30 giây, không tự ghi hoặc gọi lại; POST đã xác nhận sau đó mới ghi nhận gián đoạn trong giao dịch. Không thể chứng minh Google chưa xử lý/tính phí một request bị mất phản hồi. Sổ xác nhận ngăn tự gửi lặp, không cung cấp bảo đảm tính phí “exactly once” của dịch vụ ngoài.

## API

Đều cần phiên quản trị. POST cần CSRF (token chống yêu cầu giả mạo), Origin cùng nguồn, header UUID `Idempotency-Key` và JSON chỉ có trường cho phép.

| API | Hành vi |
|---|---|
| `GET /api/jobs/{id}/ai` | Xem trước, availability (khả năng gửi), bằng chứng, fingerprint và lượt đã lưu gần nhất; `retry_of` tùy chọn chỉ khi chủ động gửi lại |
| `POST /api/jobs/{id}/ai` | `confirmation_fingerprint`, `retry_of` mặc định rỗng; nhận/lấy lại một lượt và chờ provider nếu là lượt mới |
| `GET /api/ai/analyses/{id}` | Kết quả/bằng chứng đã lưu, so sánh với bằng chứng hiện tại; không gọi provider |

POST trả đối tượng có state thật; `running` chưa phải hoàn tất. Lỗi provider sau khi đã nhận được lưu trong đối tượng phân tích, không biến thành lỗi job gốc. HTTP 403: quyền/CSRF; 409: job chưa kết thúc, bằng chứng đổi hoặc xung đột key; 422: dữ liệu sai/đầu vào quá lớn; 429: giới hạn đồng thời/tần suất tại máy chủ; 503: key/model/migration chưa sẵn sàng. Quota của Gemini là mã lỗi `quota` trong lượt đã nhận, phân biệt với rate-limit cục bộ. Không trả raw key/settings/error body.

## Nghiệm thu thủ công với Gemini thật

Phần này **chưa được tự chạy** khi không có key; test mặc định không gọi API thật.

- **Thành công:** chọn một job backup/check đã thành công, xem trước rồi tự xác nhận một lần. Đọc tóm tắt tiếng Việt, đối chiếu từng mã E, không có sự cố tự tạo. Tải lại kết quả, xác nhận không có lần gọi mới. Theo dõi quota tại Google AI Studio riêng.
- **Lỗi có bằng chứng:** chỉ tạo tình huống lỗi trên demo thử riêng, chẳng hạn file không đọc được, không gây lỗi trên kho/runtime đang dùng. Với job mới có tín hiệu, AI có thể nêu giả thuyết cần kiểm tra; không nhận nó là kết luận chắc chắn. Không đổi quyền nguồn thật để làm mẫu.
- **Ít dữ liệu:** chọn job cũ chỉ có mã/byte count, xem cảnh báo chưa đủ dữ liệu. Không đọc lại log thô không tồn tại; không được nhận nguyên nhân cụ thể chỉ từ mã thoát.
- **Mất mạng:** trên môi trường thử riêng, ngắt kết nối ra dịch vụ trước khi xác nhận; lỗi an toàn được lưu, job gốc không đổi. Không tự gửi lặp khi mạng phục hồi. Không cần làm gián đoạn kết nối máy thật chỉ để nghiệm thu.
- **AI tắt:** đặt `allow_ai_analysis=false` trong môi trường thử, restart web; POST bị chặn, vẫn xem kết quả cũ và backup/restore/check thông thường. Trên demo đang dùng chỉ thay settings khi bạn chủ động muốn.

Không chạy lại toàn bộ test với key thật; provider fake là chủ ý để không phát sinh phí. [Báo cáo thực nghiệm và ảnh](WEB-AI-TEST-RESULTS.md) phân biệt dữ liệu mô phỏng, Restic thật, Chrome thật và Gemini thật.

## Hoàn nguyên và giới hạn

Muốn ngừng AI, đặt quyền false và restart web; giữ DB và kết quả cũ. Không thay chính sách 48/7/7/4/6, bốn snapshot hoặc timer đang tắt của demo để bật AI. Schema chỉ bổ sung, không yêu cầu phục hồi/hạ DB sau demo. Không xóa key đang dùng tự động; quản trị viên tự quản lý hoặc thu hồi key trong Google AI Studio khi cần.

Chưa nghiệm thu Gemini thật nếu chưa có lần gọi do bạn xác nhận bằng key hợp lệ. Giới hạn schema/blacklist không chứng minh model đúng, không thay người quản trị. Chưa thử mọi model/quota/mạng, proxy/TLS đặc thù, nhiều server độc lập quản lý nhiều DB hoặc crash ở mọi thời điểm. Audit hữu hạn có thể mất bằng chứng, key/mật khẩu kho vẫn cần giữ riêng. Không có chatbot, AI tự vận hành, SFTP, MCP, scheduler mới hoặc thực thi chỉ dẫn model.
