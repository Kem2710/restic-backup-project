# HTTP 400 INVALID_ARGUMENT và phép thử đúng cấu hình dashboard

Ngày 24/11/2026, giờ Việt Nam UTC+07:00. Tiếp nối [đối chiếu request](WEB-AI-REQUEST-DIAGNOSIS.md). Không gọi Gemini thật, đọc key, ghi DB/settings hoặc khởi động/dừng web/worker trong lượt này.

Báo cáo này ghi giai đoạn trước khi người dùng cung cấp kết quả probe thật schema_complexity. [Bản vá hiện tại](WEB-AI-PROVIDER-SCHEMA.md) giản lược schema provider, giữ validation backend và có log kiểm thử riêng; không coi các kết luận thiếu bằng chứng trước đó là trạng thái sau bản vá.

## Đối chiếu từng analysis

Đọc `auth.sqlite3` của demo bằng `mode=ro` và `PRAGMA query_only=ON`. Khi dựng lại fingerprint dùng engine chỉ đọc riêng, không gọi `Database.prepare_runtime`, không gọi readiness hoặc đọc key. [Bằng chứng đã lọc](test-output/stage6-schema-runtime.json).

| Analysis | Job | Giờ nhận → kết thúc | Kết quả |
|---|---|---|---|
| `d65d7998-0126-457b-aba5-8ca8b93fcabc` | `b08dd8c8-8ff1-4ac9-9ced-8fd1bafccbc9` | 18:28:10 → 18:28:14 | DB `failed/provider_rejected`; thiếu log HTTP chi tiết của lượt đó |
| `eec16d95-6783-4cd1-b99e-dd039e3cea56` | Cùng job `b08dd8c8-…` | 18:59:37 → 18:59:43 | DB `failed/provider_rejected`; log thật HTTP 400, ClientError, INVALID_ARGUMENT, 5313 ms, field_paths rỗng, sau đó finish_committed |
| `71286ef4-8e06-4252-a571-fbfd41e9b494` | `29b6e26c-5f2d-444d-a277-3ca02c4a67ed` | 17:02:20 → 17:03:02 | DB `failed/timeout`; log lượt trước là HTTP 504/ServerError |

Các lượt interrupted, 503 và 403 trước đó cũng thuộc job `29b6e26c-…`, không phải job `b08dd8c8-…`. Trong DB tại lúc kiểm tra chỉ có hai analysis cho job `b08dd8c8-…`, không có lượt timeout cho job đó. Không có analysis ID trong mô tả ảnh bổ sung để xác định chính xác ảnh đang chọn lượt nào; không gán thông báo timeout vào `eec16d95-…`.

Web PID `57508` bắt đầu 18:56:41, dùng settings demo hiện có, stdout/stderr thực trỏ tới `/home/tranvanvu/.local/state/backupctl-ai-diagnostic/run.DAEIBG/web.log`. Worker PID `20971` vẫn chạy. Chỉ đọc thuộc tính tiến trình và log đã lọc; giữ nguyên hai tiến trình.

Probe tối thiểu 1238 ms, HTTP 200, STOP, text 3 ký tự nhưng không exact OK là bằng chứng người dùng cung cấp. Nó không phải lỗi xác thực/hết token/timeout, cũng không phải nghiệm thu phân tích. Không đoán ba ký tự đó là gì.

## Fingerprint thay đổi vì đâu

Đã tính lại SHA-256 từ `request_json`, phiên bản prompt và `retry_of` của từng hàng: các fingerprint lưu đúng, không có dấu hiệu sai hash.

- `d65d7998-…` và `eec16d95-…`: evidence, model `gemini-3.1-flash-lite`, prompt, schema và các cấu hình còn lại giống nhau. Thành phần khác duy nhất là lần sau có `automatic_continuation=false`.
- Dựng request hiện tại cho `eec16d95-…` với đúng retry_of đã lưu: fingerprint **khớp**, bằng chứng giống nhau, không có thành phần thay đổi.
- Dựng request hiện tại cho `d65d7998-…`: fingerprint **không khớp**, chỉ khác cờ continuation. Không phải bằng chứng backup đã đổi.

Cảnh báo cũ dùng nhãn “Bằng chứng hiện tại đã khác” dù phép so sánh còn bao gồm model/prompt/cấu hình request. Đã sửa thành **Bằng chứng hoặc cấu hình yêu cầu đã thay đổi**, liệt kê thành phần theo danh sách đóng và ghi rõ đây không phải kết luận nguyên nhân lỗi dịch vụ. API bổ sung `changed_components`; GET không sửa trạng thái/lịch sử. Cơ chế fingerprint và kiểm tra 409 trước gửi vẫn nguyên vẹn.

## Request thực sau SDK và hai đường schema

Đối chiếu SDK **google-genai 3.6.1** đang cài, GenerateContent v1; không lấy cấu hình của Interactions API để áp dụng. Với transport giả và key tổng hợp:

| Thành phần | Request dashboard đã xác minh phía client |
|---|---|
| Endpoint | `https://generativelanguage.googleapis.com/v1/models/gemini-3.1-flash-lite:generateContent` |
| Payload nội dung | Một content text chứa JSON của evidence đã lọc |
| Chỉ dẫn | `systemInstruction.parts[].text`, khớp preview |
| Generation config | `responseMimeType=application/json`, `maxOutputTokens=2048`, `responseJsonSchema` |
| `responseSchema` | Không gửi đồng thời |
| Tools | Rỗng/không có tool hoạt động |
| Function calling tự động | Tắt trong SDK; đây là cờ local, không phải field tự chế gửi Google |
| Continuation tự động | Tắt trong SDK và có trong preview/fingerprint |
| API/model/timeout | Giữ nguyên; SDK 45000 ms, hạn ngoài ứng dụng 45 giây khi dùng mặc định |

`response_json_schema` đi qua `_transformers.t_json_schema`, hàm này trả nguyên schema. Vì vậy `$defs/$ref`, `additionalProperties=false`, bounds của chuỗi và mảng đang được gửi nguyên dưới `generationConfig.responseJsonSchema`.

`response_schema` là đường khác: `_transformers.t_schema/process_schema` chuyển qua `types.Schema`, inline `$defs/$ref`, thêm `property_ordering`; trong SDK đang cài, mock quan sát bounds như `max_items` trên object legacy được serialize dưới `responseSchema`. Test riêng xác minh cả root `additional_properties=false` còn giữ. Không được coi hai setting schema là alias hoặc tự gửi cả hai. Đường legacy này không phải request thật đã lỗi; **không tự đổi production sang response_schema**.

Nguồn: [SDK transformers v3.6.1](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/_transformers.py), [SDK models v3.6.1](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/models.py), [GenerateContent structured output](https://aistudio.google.com/docs/structured-output?generate-content=true).

### Kiểm tra schema và độ phức tạp

Schema hiện tại có hai definition hữu hạn, không đệ quy. Có `additionalProperties=false` ở object, enum đóng cho thao tác kiểm tra, cùng các bounds:

- observations tối đa 12; possible_causes tối đa 6; suggested_checks tối đa 8.
- evidence_ids của mỗi mục từ 1 đến 12.
- limitations từ 1 đến 8; giới hạn chuỗi theo Pydantic.

Tài liệu GenerateContent mô tả `$ref`, `additionalProperties`, minItems/maxItems và hỗ trợ model 3.1 Flash-Lite. [Giới hạn schema](https://aistudio.google.com/docs/structured-output?generate-content=true#limitations) nói schema được biên dịch thành máy trạng thái; bounds mảng, độ sâu và branching có thể làm tăng độ phức tạp, vượt giới hạn gây HTTP 400. Không có ngưỡng số trạng thái chung trong tài liệu để tính rồi chứng minh schema này vượt ngưỡng. Không gán mặc định `$defs`, additionalProperties hoặc một bound là nguyên nhân chỉ vì nó có mặt.

**Chưa có bằng chứng đủ để xác định keyword không tương thích hoặc độ phức tạp là nguyên nhân cụ thể.** Log thật đã lọc không giữ message trước đó, nên không thể phục hồi nó từ DB. Giữ nguyên structured output, schema provider, Pydantic, giới hạn byte/token, kiểm tra mã E và quy tắc nghiệp vụ. Mock serialize thành công không chứng minh Google chấp nhận schema thật.

## Bản vá và công cụ mới

1. `services/ai_error_details.py`: ngoài reason/field có cấu trúc, thêm bộ phân loại chỉ trả mã đóng từ tối đa 4096 ký tự message/description trong bộ nhớ: `unknown_field`, `unsupported_schema`, `schema_complexity` hoặc `invalid_argument_unclassified`. Không xuất đoạn message, tên lạ, payload hoặc mô tả tự do. `category_source` chỉ là message/field_description/none. Phân loại lời báo của dịch vụ không tự chứng minh nguyên nhân ở code; không tự sửa schema theo mã này.
2. `ai_provider.py`, `ai_diagnostics.py`, `ai_analysis.py`: truyền/log các mã trên khi gặp HTTP 400, vẫn giữ HTTP status, ErrorInfo reason, field_paths có cấu trúc và analysis/job ID. Không migration hay ghi bổ sung vào analysis cũ. `field_paths=[]` cũ không thể được suy ngược thành một field cụ thể.
3. `services/ai_evidence.py`, `routes/ai.py`, `static/ai.js`: phân biệt thành phần thay đổi trong cảnh báo fingerprint; không thay request của dashboard ở lượt này.
4. Mới `web/app/gemini_dashboard_probe.py`: dùng **chính GeminiProvider.generate, request_spec và validate_output của dashboard**, cùng model/API v1/SDK timeout/hạn ngoài/token/schema/system instruction/tools, nhưng evidence hoàn toàn tổng hợp, không ID/path/log/file backup thật. Kiểm tra giới hạn byte đầu vào trước gửi. Không SQLite, lease, timer hoặc tạo request web; không retry/continuation. Main chỉ đọc key khi người dùng truyền cờ đồng ý gọi thật.

Probe văn bản cũ `app.gemini_probe` giữ điều kiện exact OK sau strip. Công cụ mới là một phép thử khác, `probe_mode=dashboard_synthetic`; chỉ nhận thành công nếu JSON tổng hợp qua toàn bộ backend validation. Không nhận nội dung tùy ý hoặc biến unexpected_output của probe cũ thành success.

## Một bước thật có mục đích rõ ràng

**Chỉ người dùng chủ động chạy lệnh dưới một lần. Lệnh gọi Gemini thật và có thể phát sinh chi phí. Người phát triển chưa chạy bằng key thật.** Mục đích là lấy mã phân loại HTTP 400 từ cấu hình dashboard có structured output, không gửi thêm dữ liệu backup thật hoặc thử lại nguyên analysis cũ:

```bash
PYTHONPATH=/home/tranvanvu/restic-backup-project/web \
/home/tranvanvu/restic-backup-project/web/.venv/bin/python -m app.gemini_dashboard_probe \
  --settings /home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json \
  --allow-real-api
```

Không cần restart web/worker để chạy CLI này. Đợi lượt AI đang chạy kết thúc; không đồng thời bấm dashboard hoặc chạy probe khác. Không tạo file key mới hoặc đổi settings/model/timeout.

Công cụ chỉ in JSON gồm outcome, mã lỗi/HTTP status/loại exception đã lọc nếu có, reason, field_paths, rejection_category/category_source, SHA-256 request tổng hợp và thời lượng. Thành công ghi `validated_synthetic_analysis`; không tự gán HTTP 200 khi SDK không cung cấp status. Không in raw response/error/payload/key/header/text model.

| Kết quả | Cách xử lý tiếp |
|---|---|
| 400 + `unknown_field` | Dịch vụ báo trường không được nhận. Đối chiếu field_paths nếu có với wire request; chưa tự bỏ structured output |
| 400 + `unsupported_schema` | Dịch vụ báo loại/keyword schema không được hỗ trợ; có căn cứ thiết kế schema provider riêng, giữ validation backend |
| 400 + `schema_complexity` | Dịch vụ báo schema quá phức tạp; có căn cứ giảm biểu diễn/bounds chỉ ở schema provider, giữ giới hạn ở backend và cập nhật preview/fingerprint trước nghiệm thu tiếp |
| 400 + `invalid_argument_unclassified` | Không khớp các mẫu có giới hạn; dừng, không tự lặp request hoặc đổi key/timeout. Cần thêm thông tin được cho phép từ hỗ trợ Google/SDK; không tuyên bố đã sửa lỗi |
| `validated_synthetic_analysis` | Google đã trả dữ liệu tổng hợp qua validation tại lần thử đó. Chưa chứng minh analysis backup thật thành công; tiếp tục xem khác biệt dữ liệu và điều kiện dịch vụ |
| `invalid_response` | Có phản hồi nhưng không qua validation; không nới Pydantic/mã bằng chứng để nhận kết quả |
| Timeout/503/403 khác | Đây là lượt mới với lỗi riêng; không đổi kết luận HTTP 400 của eec16d95 hoặc lỗi cũ |

Gửi lại duy nhất dòng JSON kết quả; không chia sẻ key hoặc log thô. Không yêu cầu chạy lại nguyên dashboard trước khi có kết quả phân loại này.

## Nạp bản vá web khi cần

CLI hoạt động độc lập; chưa cần restart để thực hiện bước thật ở trên. Nếu muốn nạp UI cảnh báo và log mới, đợi lượt đang chạy xong, Ctrl+C đúng terminal `app.manage serve`; **giữ worker PID 20971**, không pkill/killall hoặc mở thêm server. Sau khi web cũ đã thoát, chạy:

```bash
cd /home/tranvanvu/restic-backup-project
export PYTHONPATH="$PWD/web"
export BACKUPWEB_SETTINGS="$HOME/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json"
umask 077
mkdir -p "$HOME/.local/state/backupctl-ai-diagnostic"
chmod 700 "$HOME/.local/state/backupctl-ai-diagnostic"
ai_diag_dir=$(mktemp -d "$HOME/.local/state/backupctl-ai-diagnostic/run.XXXXXX")
printf 'Log web: %s/web.log\n' "$ai_diag_dir"
web/.venv/bin/python -m app.manage serve > "$ai_diag_dir/web.log" 2>&1
```

Không migration hoặc tạo lại admin/demo. Nạp code không tự sửa lịch sử analysis. UI mới vẫn giữ lỗi của đúng analysis được chọn; thay đổi request không tự biến lỗi cũ thành thành công/timeout khác.

## Kiểm thử thực tế và giới hạn

Lượt cuối **132/132 ca đạt, 17,58 giây**: AI, probe text, request diagnostics, CLI tổng hợp mới, auth và trang. SDK thật qua MockTransport/key tổng hợp; không mạng, không web/worker mới. Kiểm tra request tổng hợp giống dashboard sau SDK, HTTP 400 không fieldViolations vẫn phân loại được ba nhóm thông báo bằng fixture, không lộ secret tổng hợp, một request, validation backend không bị bỏ, hai nhánh schema, xác nhận trước gửi và cảnh báo fingerprint không đổi lỗi lịch sử.

[Log kiểm thử cuối](test-output/stage6-schema-tests.log), [Ruff/định dạng/dependency/JS syntax](test-output/stage6-schema-quality.log). Đã kiểm tra cú pháp module `ai.js` bằng Node đi kèm Playwright, không chạy trình duyệt hoặc tuyên bố kiểm tra trực quan.

Các lượt phát triển không được tính là đạt: test legacy ban đầu nhầm bounds sau SDK là maxItems thay vì max_items, đã sửa assertion theo wire thực tế và giữ kiểm tra giá trị 12. Một lượt nhóm có 131 đạt/1 lỗi ở ca malformed SDK details trước khi có trường state trong phản hồi; đã bổ sung assertion HTTP để lưu bằng chứng, ca riêng đạt, lượt 132 ca sau đó đạt. Chưa xác định nguyên nhân cụ thể của lần lỗi thoáng qua đó; không bỏ/skip/xfail hoặc giảm kiểm tra. Không nhận lượt cuối là chứng minh mọi tương tác luôn ổn định.

Chưa nghiệm thu Google thật chấp nhận request có structured output, chưa chứng minh nguyên nhân schema cụ thể và chưa chạy lại toàn bộ web/Bash/Chrome. File code thay đổi: `services/ai_error_details.py`, `ai_provider.py`, `ai_diagnostics.py`, `ai_analysis.py`, `ai_evidence.py`, `routes/ai.py`, `static/ai.js`; mới CLI và `tests/test_gemini_dashboard_probe.py`, cập nhật assertion `tests/test_ai_request_diagnostics.py`. Tài liệu bổ sung/cập nhật liên kết để phân biệt các lượt chẩn đoán.
