# Chẩn đoán dashboard từ chối request Gemini — ngày 24/11/2026

Tiếp nối [chẩn đoán timeout](WEB-AI-TIMEOUT.md) và [chẩn đoán text của probe](WEB-AI-PROBE-OUTPUT.md). Giờ dưới đây là Việt Nam, UTC+07:00. Không gọi Gemini, đọc file key hoặc gửi lại request thật trong lượt này.

Sau khi người dùng nạp bản vá, analysis `eec16d95-…` thực sự nhận HTTP 400 INVALID_ARGUMENT, không có field path. [Báo cáo tiếp theo](WEB-AI-SCHEMA-DIAGNOSIS.md) tách riêng fingerprint/thời điểm, so sánh hai đường schema và cung cấp CLI tổng hợp để người dùng tự gọi một lần; không lặp yêu cầu gửi lại nguyên analysis cũ.

## Bằng chứng trên máy đang chạy

Đã nhận diện bằng cổng/PID, lệnh chạy, `BACKUPWEB_SETTINGS`, cwd và file descriptor SQLite (tham chiếu file đang mở):

| Thành phần | Giá trị đã quan sát |
|---|---|
| Web | PID `20185`, `python -m app.manage serve`, bắt đầu 18:24:15, giữ cổng 127.0.0.1:8000 |
| Worker | PID `20971`, `python -m app.manage worker`, bắt đầu 18:24:54 |
| Cwd cả hai | `/home/tranvanvu/restic-backup-project` |
| Settings cả hai | `/home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json` |
| SQLite thực đang mở | `web-runtime/auth.sqlite3` dưới demo trên, xác nhận bằng fd của cả hai PID |
| stdout/stderr web | `/dev/pts/0`, terminal trực tiếp |
| stdout/stderr worker | `/dev/pts/2`, terminal trực tiếp |
| `/tmp/backupctl-ai-diagnostic.*/web.log` | Không có file khớp; không giả định đã chuyển đi nơi khác |

Chỉ lấy các biến môi trường cấu hình trong danh sách cho phép để xác minh; không xuất toàn bộ env. Không đọc dữ liệu từ terminal, không tìm key, không dừng hoặc chạy thêm web/worker. Các PID chỉ là bằng chứng tại thời điểm kiểm tra, không dùng chúng làm lệnh kill sau này.

SQLite được mở trực tiếp `mode=ro` và `PRAGMA query_only=ON`, không qua Database của ứng dụng. Analysis `d65d7998-0126-457b-aba5-8ca8b93fcabc` liên quan **đúng job** `b08dd8c8-8ff1-4ac9-9ced-8fd1bafccbc9`, khớp ID người dùng chép; không sửa quan hệ.

| Trường analysis | Giá trị đã lưu |
|---|---|
| State/error | `failed/provider_rejected` |
| Model | `gemini-3.1-flash-lite` |
| Nhận | 18:28:10 |
| Deadline sổ yêu cầu | 18:28:56 |
| Kết thúc | 18:28:14 |

Schema 6 không lưu HTTP status, SDK exception type, ErrorInfo/reason hoặc field violations riêng. Chỉ có error_code an toàn, request/evidence và các mốc thời gian. `provider_rejected` được code hiện tại ánh xạ từ HTTP 400; đây là đối chiếu code, **không phải HTTP status đã đọc được từ bản ghi/log của lần gọi cũ**. Không có log file để chứng minh lý do Google báo cho request này. Không kết luận schema/field nào sai từ thông báo UI chung.

Kết quả probe do người dùng cung cấp: HTTP 200 đo từ client, 1238 ms, một candidate STOP, text length 3, không khớp OK, output 2 token, prompt 6 token, không có thought part và không có thinking count. Điều này cho thấy request tối thiểu có văn bản trả về nhưng không đạt exact OK; không có bằng chứng lỗi xác thực, timeout hoặc hết token ở lượt đó. Không có thought part không chứng minh hoàn toàn không suy nghĩ.

## So sánh request sau SDK

SDK đang cài **google-genai 3.6.1**, kiểm tra bằng `httpx2.MockTransport` chặn cả transport đồng bộ/bất đồng bộ. Chỉ dùng key và evidence tổng hợp trong runtime tạm. Gọi đúng `client.aio.models.generate_content`, không dùng cấu hình Interactions API.

| Thành phần | Probe | Dashboard |
|---|---|---|
| API/đường dẫn | `v1/models/gemini-3.1-flash-lite:generateContent` | Cùng API/model |
| Nội dung | Câu cố định `Reply with exactly OK.` | JSON bằng chứng đã lọc |
| `systemInstruction` trên wire | Không có | Đúng chỉ dẫn trong preview |
| `generationConfig.responseMimeType` | `text/plain` | `application/json` |
| `generationConfig.responseJsonSchema` | Không có | Đúng `response_json_schema` trong preview; `$defs`, `$ref`, bounds và `additionalProperties` giữ nguyên |
| Token, timeout, deadline SDK | 2048; 45000 ms; `X-Server-Timeout: 45` khi dùng mặc định | Cùng các giá trị này |
| Tools | Rỗng | Rỗng |
| Automatic function calling | Tắt trong cấu hình SDK | Tắt trong cấu hình SDK; đây là cờ local, không biến thành lời gọi tool trên wire |
| Automatic continuation | Tắt | Bản vá đặt tắt và đưa cờ vào preview/fingerprint |

Test kiểm tra trực tiếp schema, system instruction và contents sau SDK bằng với bản xác nhận; SDK không tự loại `$defs/$ref` trong đường này. Không suy luận dịch vụ chấp nhận toàn bộ schema chỉ vì SDK serialize được.

[Hướng dẫn GenerateContent structured output](https://aistudio.google.com/docs/structured-output?generate-content=true) có ví dụ Pydantic `response_json_schema`, `$ref`, mô tả `additionalProperties` và liệt kê model 3.1 Flash-Lite hỗ trợ. [API versions](https://aistudio.google.com/api-reference/api-versions) liệt kê structured output/system instruction trong v1. Chưa có bằng chứng cụ thể đủ để đổi schema tương thích hoặc bỏ một keyword; do đó **không sửa schema, Pydantic hoặc kiểm tra mã bằng chứng/nghiệp vụ**. Nội dung tài liệu và giới hạn của từng model không thay thế một lỗi thật có field path được xác minh.

## Bản vá có phạm vi giới hạn

- Thêm `web/app/services/ai_error_details.py`: chỉ trích `error.status`, `google.rpc.ErrorInfo.reason` theo danh sách mã đóng; chỉ trích `google.rpc.BadRequest.fieldViolations[].field` khi đúng loại. Không đọc message/description để suy ra field hoặc in chúng. Danh sách field path được dựng từ các tên cấu hình/schema backend hiện có. Chuẩn hóa camelCase và kiểu `properties[summary]`/`properties['summary']`; tên lạ, path chứa dữ liệu, field dài hoặc không thuộc danh sách chuyển thành `UNKNOWN`. Tối đa 8 field, không lấy metadata/domain tự do.
- `ai_provider.py`: chuyển reason/field đã lọc vào ProviderFailure cùng status/exception type, không lưu raw error. Sửa một lỗi xác minh bằng mock: `details.details=null` trước đây có thể làm hỏng chính nhánh xử lý APIError khi duyệt danh sách; nay vẫn ánh xạ đúng `provider_rejected`. Không có bằng chứng lỗi malformed details này xảy ra trong request thật đã qua.
- `ai_diagnostics.py`, `ai_analysis.py`: dòng `provider_failed` có analysis_id, job_id, sdk_status, provider_reason và field_paths đã được kiểm tra lại theo danh sách cho phép, cùng thời gian/thời lượng. Các mốc trong khối xử lý phân tích cũng có job_id. Không có migration hoặc cột DB mới; metadata mới chỉ nằm trong log cho lần mới, không bổ sung vào lịch sử cũ.
- `ai_provider.request_spec()` thêm `automatic_continuation=false`. SDK mặc định có thể tự gọi tiếp khi model trả CONTINUATION và token nối tiếp; `attempts=1` chỉ chặn retry HTTP, không chặn tính năng này. Bản vá tắt tự nối tiếp, preview/fingerprint chứa cờ giống cấu hình thực. Test tái hiện trường hợp đó qua mock chỉ có một HTTP request. Không tuyên bố CONTINUATION là nguyên nhân của request thật bị từ chối.
- `gemini_probe.py`: thêm ba cờ so sánh hữu hạn `ok_case_insensitive`, `ok_with_period`, `ok_with_surrounding_pair` (một cặp dấu nháy đơn/đôi/backtick/ngoặc tròn/vuông quanh đúng OK). Không in text, không đổi điều kiện exact OK sau strip và không nhận các dạng này là success.

Ví dụ **log mô phỏng**, không phải lỗi thật đã xác minh:

```json
{
  "stage": "provider_failed",
  "sdk_status": 400,
  "provider_reason": "INVALID_ARGUMENT",
  "field_paths": ["generation_config.response_json_schema.properties.summary.maxLength"]
}
```

Đường dẫn `summary.maxLength` trên chỉ là fixture để kiểm tra lọc log; không khẳng định Google đã báo field này. Nếu dịch vụ chỉ gửi message tự do mà không có BadRequest/fieldViolations, log mới sẽ có field_paths rỗng. Không thể đoán field bằng cách bỏ lần lượt các ràng buộc an toàn.

## Kiểm thử thực tế

Lượt cuối **113/113 ca đạt, 17,00 giây**: nhóm AI, probe, diagnostics/request mới, xác thực và trang. Dùng provider giả hoặc SDK thật qua MockTransport; HTTP 400/field violation và CONTINUATION được mô phỏng, không phải request thật đã tái hiện. Có test xuyên HTTP/TestClient, SQLite tạm, bảo toàn job, idempotency, log không lộ secret, so sánh wire/preview và fingerprint thay đổi khi cờ request đổi. Preview cũ thiếu cờ bị từ chối 409 trước khi gọi provider. Không gọi Gemini, không dùng key thật hoặc DB demo để ghi.

Ruff đạt, **60 file Python** đúng định dạng, dependency check được ghi trong [log chất lượng](test-output/stage6-request-quality.log). [Log 113 ca](test-output/stage6-request-tests.log), [bằng chứng runtime đã lọc](test-output/stage6-request-runtime.json). Không chạy lại toàn bộ web, Bash, Chrome hoặc Restic integration trong lượt này; kết quả nghiệm thu cũ vẫn là lịch sử riêng.

## Người dùng nạp bản vá và lưu log ở vị trí bền hơn

**Chỉ cần restart web**, vì provider/request/log được nạp trong web. Giữ worker đang chạy. Đợi phân tích hiện tại kết thúc, Ctrl+C ở đúng terminal chạy `app.manage serve` (lúc kiểm tra là `/dev/pts/0`); không killall/pkill hoặc chạy web thứ hai. Kiểm tra lại cổng trước vì PID có thể thay đổi:

```bash
ss -ltnp '( sport = :8000 )'
```

Khi web cũ đã thoát, ở terminal web chạy:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
test -f "$BACKUPWEB_SETTINGS"
umask 077
mkdir -p "$HOME/.local/state/backupctl-ai-diagnostic"
chmod 700 "$HOME/.local/state/backupctl-ai-diagnostic"
ai_diag_dir=$(mktemp -d "$HOME/.local/state/backupctl-ai-diagnostic/run.XXXXXX")
printf 'Log web: %s/web.log\n' "$ai_diag_dir"
web/.venv/bin/python -m app.manage serve > "$ai_diag_dir/web.log" 2>&1
```

Thư mục mới riêng và file log do umask tạo quyền hạn chế, không ghi đè log cũ. Lượt phát triển chỉ cung cấp lệnh này, chưa tạo thư mục/log hoặc restart thay người dùng. Terminal web giữ foreground; từ terminal khác xem file vừa in, không đọc terminal đầu vào và không bật SDK/HTTP debug.

## Xác nhận dashboard đúng một lần và lấy bằng chứng mới

1. Xác nhận web mới có mốc `server_started` trong file log riêng. Đăng nhập bằng admin cũ; không migration, tạo demo/admin hoặc đổi model/key/timeout.
2. Mở lại analysis `d65d7998-0126-457b-aba5-8ca8b93fcabc`, chọn **Xem trước và xác nhận gửi lại**. Kiểm tra đúng job/model và dữ liệu gửi. Tải lại preview để có fingerprint mới chứa cờ tắt continuation; bản xác nhận cũ có thể bị 409 theo thiết kế.
3. Khi chủ động chấp nhận một lần API có thể tính phí, nhấn **Gửi phân tích** một lần, giữ tab và đợi. Người phát triển không thực hiện bước này.
4. Lấy UUID analysis mới từ URL. Nếu mất phản hồi, chỉ GET phân tích đã lưu; không nhấn tạo lần gửi khác. Lọc log ở terminal khác bằng hai lệnh dưới, thay đường dẫn run và UUID bằng giá trị mới thực:

   ```bash
   ai_diag_log="$HOME/.local/state/backupctl-ai-diagnostic/run.XXXXXX/web.log"
   rg 'AI_DIAGNOSTIC ' "$ai_diag_log" | rg -F 'UUID_ANALYSIS_MOI'
   ```

5. Cung cấp các dòng đã lọc của analysis mới. Nếu `provider_failed`, đối chiếu job_id, sdk_status, provider_reason và field_paths. `UNKNOWN`/`NOT_PROVIDED` hoặc danh sách rỗng là thiếu dữ liệu, không tự nhận một nguyên nhân. Nếu provider trả kết quả nhưng `invalid_response`, backend đã từ chối schema/bằng chứng/nghiệp vụ; không sửa thành success.

`finish_committed` chỉ chứng minh DB đã lưu trạng thái cuối; không đồng nghĩa phân tích succeeded. Chỉ kết quả hợp lệ được lưu mới hoàn thành phần gọi dashboard. Không chia sẻ key, payload, headers hoặc toàn bộ log vận hành; chỉ các dòng `AI_DIAGNOSTIC` đã lọc.
