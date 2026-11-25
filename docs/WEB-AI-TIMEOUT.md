# Đối chiếu HTTP 504 và công cụ kiểm tra Gemini độc lập

Ngày 24/11/2026, giờ Việt Nam. Tiếp nối [báo cáo chẩn đoán](WEB-AI-DIAGNOSIS.md) và [hướng dẫn AI](WEB-AI.md). Không chạy API thật trong lượt phát triển này.

Sau lượt HTTP 504 dưới đây, người dùng đổi sang `gemini-3.1-flash-lite` và nhận unexpected_output: xem [cách SDK đọc text/thinking và metadata probe mới](WEB-AI-PROBE-OUTPUT.md). Bản CLI hiện tại đo HTTP status qua response hook, không tự gán 200; các kết quả 11 ca cuối tài liệu này là lượt kiểm thử ban đầu.

## Bằng chứng mới đã đọc

Analysis `71286ef4-8e06-4252-a571-fbfd41e9b494`, log `/tmp/backupctl-ai-diagnostic.TODzJR/web.log`. Đọc SQLite bằng `mode=ro` và `PRAGMA query_only=ON`, chỉ trường vòng đời và cấu hình request, không lấy evidence/contents/system prompt để in. Không đọc file key.

- Nhận lúc **17:02:20**, deadline trong sổ yêu cầu **17:03:06**, kết thúc **17:03:02**.
- DB lưu `failed`, `error_code=timeout`. Request đã lưu chọn `gemini-3.8-flash`, JSON Schema, `max_output_tokens=2048`, không tool, không function calling tự động, không đặt thinking riêng.
- Log: `reserved → provider_started → provider_failed` với `elapsed_ms=41824`, `exception_type=ServerError`, `sdk_status=504`, `error_code=timeout`, rồi `finish_started → finish_committed`.
- Không có `application_timeout` cho analysis này. Không có dấu hiệu lỗi commit ở lượt này. Không thay đổi job gốc.

**Kết luận:** SDK nhận phản hồi lỗi HTTP 504 và ứng dụng lưu kết thúc. Mã `timeout` trong DB là ánh xạ chung của ứng dụng, không có nghĩa mọi lỗi timeout cùng một loại. Không thể kết luận vì sao dịch vụ hết hạn chỉ từ thời lượng 41,824 giây; chưa có bằng chứng về hàng chờ, tải dịch vụ, xử lý schema, mức thinking hoặc một giới hạn nội bộ cụ thể.

## Cấu hình thực tế và đường truyền SDK

Phiên bản cài trong `web/.venv`: `google-genai 3.6.1`, `httpx2/httpcore2 2.16.2`, `tenacity 9.1.4`; có `httpx 0.28.1`, không có `aiohttp`. SDK chọn nhánh HTTPX bất đồng bộ. Đối chiếu mã nguồn cài tại `web/.venv/lib/python3.14/site-packages/google/genai/`, mã ứng dụng và request đã lưu; không bắt lại request mạng thật của lượt đã qua.

| Thành phần | Giá trị và ý nghĩa |
|---|---|
| API/endpoint | Gemini Developer API, `v1`, `https://generativelanguage.googleapis.com` |
| Model | `gemini-3.8-flash`; không đổi model |
| HTTP timeout của SDK | `HttpOptions.timeout=45000`, **mili giây** |
| Timeout HTTPX | SDK chia 1000 thành `45.0` giây; timeout connect/read/write/pool được đặt cùng mức. Đây không phải cam kết tổng thời gian cả tác vụ đúng 45 giây |
| Hạn gửi tới dịch vụ | SDK tự thêm `X-Server-Timeout: 45` bằng `ceil(timeout_seconds)` nếu chưa có; ứng dụng không tự ghi header này |
| Hạn ngoài ứng dụng | `asyncio.wait_for(provider.generate(...), 45)` giây, bao quanh cả khởi tạo/chờ/đóng async client; độc lập với timeout đọc HTTP |
| Sổ yêu cầu | `deadline_at=created_at+46`, rồi GET suy ra mất kết quả khi quá thêm 30 giây; đây không phải deadline mới gửi Google |
| Retry | `HttpRetryOptions(attempts=1)` tính cả lần đầu; **không retry**. Không có vòng retry ngoài ở ứng dụng |
| Đầu ra | `application/json` + `response_json_schema`, giới hạn 2048 token; Pydantic và kiểm tra mã bằng chứng giữ nguyên |
| Thinking | Không gửi `thinking_config`, không đặt `temperature/top_p/top_k`; dùng mặc định model, không phải tắt thinking |

Nguồn đối chiếu phiên bản: [SDK `_api_client.py` v3.6.1](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/_api_client.py), [kiểu `HttpOptions`/retry v3.6.1](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/types.py). Các hàm cài `get_timeout_in_seconds`, `populate_server_timeout_header`, `retry_args` xác nhận đơn vị, header hạn và số lần thử. Không thấy một mặc định SDK 30 giây ghi đè giá trị 45000 này.

Tài liệu hiện hành xác nhận [structured output và thinking có trong v1](https://aistudio.google.com/api-reference/api-versions#feature-support), [model 3.8 Flash](https://aistudio.google.com/docs/models/gemini-3.8-flash) có đầu ra văn bản và giới hạn lớn hơn 2048 token. [Bảng thinking](https://aistudio.google.com/docs/thinking#thinking-levels) ghi model mặc định bật mức medium. Đây là mặc định được công bố, không phải đo lượng thinking của lần bị lỗi.

[Tài liệu schema](https://aistudio.google.com/docs/structured-output#json-schema-support) lưu ý một số ràng buộc độ dài chuỗi được bỏ qua phía dịch vụ. Backend vẫn kiểm tra lại chúng, không nới schema. Không thấy bằng chứng lỗi tham số không tương thích ở lượt 504; SDK dựng được request qua mock không chứng minh dịch vụ chấp nhận đầy đủ nội dung trong mọi lần gọi.

## Phân biệt ba đường timeout

| Dấu vết | Kết luận được phép |
|---|---|
| `provider_failed`, `ServerError`, HTTP 504 | Đã nhận phản hồi lỗi HTTP từ dịch vụ/gateway; không phải ReadTimeout của HTTP client |
| `provider_failed`, `ReadTimeout`, không có HTTP status | Client báo quá hạn đọc; không suy ra Google chưa nhận hoặc chưa xử lý |
| `application_timeout`, `TimeoutError` | Hết hạn `asyncio.wait_for` ngoài ứng dụng; không tự chứng minh nguyên nhân bên trong |

[SDK phân loại 5xx thành ServerError](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/errors.py). Một lỗi trước đó có 503/403 không xác định nguyên nhân của lần 504 hiện tại. Không đổi key, model hoặc nâng timeout chỉ vì đổi loại lỗi.

## Công cụ để người dùng chủ động chạy

File mới `web/app/gemini_probe.py`. Không import/khởi tạo ứng dụng FastAPI, Database hoặc worker. Đọc settings và dùng hàm kiểm tra file key hiện có **chỉ khi người dùng truyền `--allow-real-api`**. Không có cờ này thì thoát `64`, không đọc settings/key và không gọi SDK.

**Lệnh dưới gọi API thật một lần, có thể phát sinh chi phí. Người phát triển chưa chạy lệnh này bằng key thật.** Có thể chạy ở terminal riêng khi web/worker vẫn đang chạy; nó là công cụ CLI, không mở thêm server hoặc cổng.

```bash
PYTHONPATH=/home/tranvanvu/restic-backup-project/web \
/home/tranvanvu/restic-backup-project/web/.venv/bin/python -m app.gemini_probe \
  --settings /home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json \
  --allow-real-api
```

Công cụ gửi duy nhất `Reply with exactly OK.`. Cùng model đọc từ settings, API v1, endpoint, trust_env=false, timeout SDK và max token của ứng dụng; không schema JSON, system prompt ứng dụng, bằng chứng backup hoặc tools. Không đặt thinking riêng; giữ mặc định model để so sánh. Giới hạn token vẫn 2048 theo settings để không tạo một giới hạn suy luận quá nhỏ khác với ứng dụng, dù câu trả lời yêu cầu rất ngắn.

Hạn ngoài **của công cụ** là `ai_timeout_seconds+5`, hiện 50 giây, chừa khoảng quan sát lỗi SDK ở mức 45 giây. Điều này không đổi hạn ngoài 45 giây của web, header deadline 45 giây hoặc settings. Không gọi thêm models.list/healthcheck/refresh credential, không retry SDK hoặc CLI. Request CLI này nằm ngoài sổ yêu cầu web, nhưng vẫn có thể sử dụng quota và tính phí ở Google; không chạy đồng thời với một lần phân tích khác để so sánh.

Chỉ in một JSON kết quả. Text thành công phải khớp `OK` sau strip và không báo cắt cụt/chặn; mọi text khác bị giấu. Bản mới có metadata theo danh sách trường cho phép để phân biệt thiếu text/thinking/hết token/bị chặn, HTTP status quan sát được và thời lượng. Tắt log/warning SDK trong tiến trình CLI, không in raw exception, body hoặc headers. Không ghi file kết quả, settings, DB, kho hoặc timer. Đã tắt automatic continuation của SDK để không tự gửi request nối tiếp.

| Kết quả CLI | Cách quyết định bước tiếp |
|---|---|
| `outcome=success`, `result=OK`, HTTP 200 | Request văn bản tối thiểu hoạt động ở thời điểm thử. Chưa nghiệm thu phân tích có schema; tập trung khác biệt prompt/schema/dữ liệu, thinking và tải dịch vụ theo thời điểm. Không kết luận chắc chắn code ứng dụng sai |
| `code=http_error`, HTTP 504/503 | Lỗi cũng xuất hiện khi không có bằng chứng backup/schema ứng dụng. Không thể quy riêng cho request phân tích; dừng ở log này, không lặp gọi ngay |
| HTTP 401/403 | Kiểm tra lại quyền/key/project; không tăng timeout để sửa lỗi quyền |
| HTTP 400/404 | Kiểm tra tham số/model/API/quyền model; không tự đổi model để che lỗi |
| `read_timeout` hoặc `sdk_timeout` | Lỗi transport/deadline client; không đồng nhất với phản hồi HTTP 504 |
| `probe_deadline` | Hết hạn ngoài của công cụ, hiện 50 giây; chưa xác định dịch vụ có xử lý/tính phí hay không |
| `unexpected_output`, HTTP 200 | Có phản hồi nhưng không đúng `OK`; không in nội dung đó và không nhận là probe thành công |
| `not_sent` | Chưa gửi: thiếu xác nhận, thiếu model hoặc key chưa qua kiểm tra. Không cần gửi key vào chat |

## Đề xuất về thời hạn và nạp lại code

**Giữ cấu hình hiện tại để lấy kết quả probe đầu tiên.** Timeout SDK không bị đặt nhầm thành 45 ms hoặc một hạn 30 giây. Header deadline 45 giây là có thật, nhưng không chứng minh tăng nó sẽ giải quyết lỗi 504 này.

Hiện chỉ có một setting `ai_timeout_seconds`, dùng cho cả SDK và hạn ngoài web. Không thể khai báo độc lập hai mức SDK/web bằng settings hiện có. Nếu sau probe có lý do đo đạc để đổi thiết kế, nên đặt SDK ở mức T và hạn ngoài web lớn hơn T một khoảng có giới hạn, ví dụ T+5 giây để nhận lỗi SDK/đóng client; đồng thời phải cập nhật deadline trong sổ yêu cầu. Đây là đề xuất kỹ thuật cần kiểm thử, không phải khuyến nghị chính thức của Google về con số 5 và **chưa áp dụng vào web**. Chỉ tăng một setting hiện có sẽ tăng cả hạn SDK, deadline gửi Google và hạn ngoài; không nên làm trước khi biết kết quả tối thiểu.

Không sửa chức năng web, provider, schema hoặc settings trong lượt này. Hai file code mới là CLI và test; hai tài liệu được cập nhật. **Không cần restart web/worker để chạy CLI.** Các thay đổi cấu hình web trong tương lai mới cần người dùng Ctrl+C đúng terminal `app.manage serve`, rồi chạy lại với cùng settings; không dừng worker chỉ để nạp phần AI.

## Kiểm thử thực sự đã chạy

**11/11 ca đạt, 0,58 giây**, key tổng hợp, SDK `3.6.1` thật nhưng cả transport đồng bộ/bất đồng bộ đều bị thay bằng `httpx2.MockTransport`; không có kết nối mạng. Kiểm tra wire request (request sau khi SDK dựng) của cả provider ứng dụng và CLI: đường dẫn v1/model, HTTP timeout bốn pha 45 giây, header hạn 45 giây, schema/tokens/thinking, một request khi nhận 403/503/504/ReadTimeout. Kiểm tra cờ xác nhận, key thiếu, settings lỗi, đầu ra chứa secret tổng hợp bị giấu, hạn ngoài công cụ và không tạo/thay đổi runtime/file.

[Log unit test](test-output/stage6-probe-tests.log), [Ruff/định dạng/dependency](test-output/stage6-probe-quality.log), [metadata chẩn đoán đã lọc](test-output/stage6-timeout-runtime.json). Các lượt phát triển chưa đạt không tính vào kết quả cuối. Không chạy lại toàn bộ web/Bash/Chrome, không khởi động thêm web/worker và không đọc key thật. Giữ giấy phép và mã nguồn SDK cài đặt nguyên vẹn.
