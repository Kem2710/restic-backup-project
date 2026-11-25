# Chẩn đoán probe không nhận được đáp án OK

Ngày 24/11/2026. Tiếp nối [đối chiếu timeout và công cụ probe](WEB-AI-TIMEOUT.md). Người dùng chủ động đổi model sang `gemini-3.1-flash-lite` và cung cấp kết quả:

```json
{"code":"unexpected_output","elapsed_ms":43163,"http_status":200,"outcome":"failed"}
```

Lượt tiếp theo probe đã có text STOP nhưng không khớp OK, còn dashboard báo từ chối: [báo cáo đối chiếu request và log mới](WEB-AI-REQUEST-DIAGNOSIS.md). Probe hiện bổ sung ba cờ so sánh hữu hạn `ok_case_insensitive`, `ok_with_period`, `ok_with_surrounding_pair`; đây chỉ là chẩn đoán, không thay exact OK hoặc nhận unexpected_output là thành công.

Đã đọc code probe, test và SDK cài `google-genai 3.6.1`; chỉ đọc ba trường settings không nhạy cảm để đối chiếu model/timeout/token. File hiện khai báo model mới, không khai báo riêng hai giới hạn, nên mặc định code là 45 giây và 2048 token. Không đọc key, DB hoặc gửi request thật trong lượt này. Kết quả trên do người dùng cung cấp; không có response thô hoặc metadata cũ để tái dựng nguyên nhân.

## Điều đã xác minh

1. Code cũ đã dùng `response.text.strip() == "OK"`: bỏ khoảng trắng đầu/cuối trước khi so sánh chính xác, có phân biệt hoa/thường. Khoảng trắng bên ngoài không giải thích được lỗi này. Không nhận `ok`, text có dấu nháy hoặc nội dung tùy ý là `OK`.
2. SDK chỉ lấy text của **candidate đầu tiên** (một phương án trả lời), nối các text part và bỏ part có `thought=True`. Không dùng text của candidate sau để thay đáp án đầu tiên.
3. `response.text` là `None` khi không có candidates, content/parts hoặc không có text part được dùng. Thinking-only và phần trả về phi văn bản cũng có thể cho `None`. Một text part rõ ràng chứa chuỗi rỗng cho `""`; chuỗi toàn khoảng trắng vẫn là chuỗi nhưng không khớp sau strip.
4. `http_status=200` cũ được công cụ **gán cố định sau khi SDK trả về bình thường**; nó không phụ thuộc vào text có rỗng không. SDK cài đặt kiểm tra lỗi HTTP trước khi trả đối tượng, nhưng probe cũ không tự đọc status từ transport. `sdk_http_response` của đối tượng trả về ở đường này chỉ giữ headers, không có numeric status để đọc lại. Không xem trường 200 cũ là bằng chứng phân tích thành công.
5. Lỗi `unexpected_output` chỉ chứng minh không nhận được text khớp điều kiện của probe; chưa phân biệt text khác OK, không có text, bị chặn hoặc hết token. Thời lượng 43,163 giây không xác định được trường hợp nào.

Nguồn đối chiếu: [SDK types.py v3.6.1 — GenerateContentResponse._get_text](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/types.py), [SDK models.py](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/models.py), [kiểm tra HTTP của SDK](https://github.com/googleapis/python-genai/blob/v3.6.1/google/genai/errors.py). Không sửa mã nguồn hoặc giấy phép SDK.

## Thay đổi chỉ trong công cụ CLI

`web/app/gemini_probe.py` bổ sung response hook (hàm nhận sự kiện phản hồi) cho HTTP client bất đồng bộ: chỉ lấy số `status_code`, không lấy body/headers. Khi quan sát được status, JSON có `http_status_source="http_client"`; nếu không quan sát được, bỏ `http_status` và ghi `http_status_source="unavailable"`, không tự điền 200. Lỗi HTTP do SDK báo vẫn dùng status số an toàn từ APIError.

Khi SDK trả đối tượng bình thường, thêm `diagnostics` với danh sách trường cố định:

| Trường | Ý nghĩa |
|---|---|
| `sdk_returned` | SDK đã trả đối tượng, không phải xác nhận nội dung đúng |
| `candidate_count` | Tổng số candidates |
| `finish_reason` | Lý do kết thúc của candidate đầu, theo danh sách cho phép |
| `text_is_none` | Phân biệt None với chuỗi rỗng |
| `has_text`, `text_length` | Có chuỗi khác rỗng và số ký tự Unicode, chưa strip; không in text |
| `ok_after_strip` | Kết quả so sánh chính xác text sau strip với OK |
| `has_thought_parts` | Có part `thought=True` trong candidate đầu; false không chứng minh model không suy nghĩ |
| `prompt_token_count` | Số token prompt do SDK cung cấp |
| `output_token_count` | `candidates_token_count`, tổng token các candidates theo SDK |
| `thinking_token_count` | `thoughts_token_count`, không phải đếm độ dài phần suy nghĩ |
| `block_reason` | Mã chặn prompt theo danh sách cho phép |

Trường token không có hoặc không hợp lệ được ghi `null`, không dựng số 0. Mã finish/block thiếu là `NOT_PROVIDED`; mã ngoài danh sách là `UNKNOWN`, không in giá trị lạ. Không xuất thông báo chặn tự do, text, parts, signature, response, metadata thô, exception, headers hoặc key.

Giữ điều kiện text sau strip phải đúng `OK`; thêm chặn thành công nếu finish báo cắt cụt/lỗi hoặc prompt bị chặn. Ví dụ text khớp OK nhưng `finish_reason=MAX_TOKENS` vẫn là `failed`, không che tình trạng hết token. Không sửa điều kiện của phân tích web.

SDK còn có tính năng tự nối tiếp khi nhận `CONTINUATION` và continuation token, khác retry HTTP. Probe mới đặt `automatic_continuation=False` để giữ một request. `HttpRetryOptions(attempts=1)` và function calling tắt được giữ nguyên. Chưa có bằng chứng probe cũ đã gặp continuation; không suy ra số lần gọi thực của lượt cũ chỉ từ JSON cuối.

## Thinking và mức 2048 token

[Model card](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) công bố hỗ trợ thinking và output lớn hơn 2048 token. [Hướng dẫn đúng generateContent](https://aistudio.google.com/docs/thinking?generate-content=true#thinking-levels) ghi `gemini-3.1-flash-lite` mặc định `minimal`, có các mức minimal/low/medium/high. Minimal không bảo đảm hoàn toàn không suy nghĩ. Không áp dụng mặc định medium của model 3.8 vào model mới.

[Giới hạn token trong generateContent](https://aistudio.google.com/docs/thinking?generate-content=true#token-limits) tính cả thinking và câu trả lời; nếu hết giới hạn trong khi suy nghĩ, model có thể trả `MAX_TOKENS` với text rỗng/cắt cụt. Đây là khả năng được tài liệu mô tả, **chưa phải nguyên nhân của probe thật đã qua**, vì JSON cũ không có finish reason/token usage.

Đề xuất có điều kiện, chưa áp dụng:

- Nếu lần mới có `MAX_TOKENS`, không có output và thinking sử dụng gần ngưỡng, đã có bằng chứng về việc chạm giới hạn. Khi đó mới cân nhắc một thử nghiệm riêng tăng giới hạn trong mức settings cho phép; ghi nhận ảnh hưởng chi phí/thời gian. Không giảm `max_output_tokens` để ép thinking thấp hơn.
- Model đã mặc định minimal; không tự chuyển sang low/medium vì đó có thể là tăng mức suy luận. Gemini 3 dùng `thinking_level`; không tự áp `thinking_budget=0` của Gemini 2.5 để tắt thinking.
- Nếu có mã chặn, xử lý theo mã đó; không nới kiểm tra an toàn hoặc nhận nội dung bất kỳ là OK.
- Nếu `STOP`, có text nhưng `ok_after_strip=false`, đó là đáp án không khớp kiểm tra, không đủ căn cứ sửa timeout. Giữ text kín như yêu cầu.
- Nếu xuất hiện lỗi timeout mới, đối chiếu HTTP 504, ReadTimeout hoặc `probe_deadline` riêng. Lượt unexpected_output cũ đã vào nhánh SDK trả về; không sửa timeout để thay đổi cách xác nhận text.

## Người dùng chủ động chạy thêm đúng một lần

**Lệnh này gọi Gemini thật và có thể phát sinh chi phí. Người phát triển chưa chạy bằng key thật.** Dùng model trong settings hiện có; không truyền model/token/thinking/timeout mới và không ghi bất kỳ dữ liệu vận hành nào:

```bash
PYTHONPATH=/home/tranvanvu/restic-backup-project/web \
/home/tranvanvu/restic-backup-project/web/.venv/bin/python -m app.gemini_probe \
  --settings /home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json \
  --allow-real-api
```

Chỉ chạy một lần ở terminal riêng, chờ kết thúc rồi cung cấp dòng JSON có `diagnostics`. Không gửi key hoặc toàn bộ log. SDK timeout vẫn 45 giây và hạn ngoài probe 50 giây khi settings không đặt riêng. Không bật include_thoughts, đổi prompt, schema hoặc tự gửi thêm request. **Không cần restart web/worker** để dùng CLI vừa sửa; không khởi động thêm server.

Ngay cả khi probe trả OK, đó chỉ là kiểm tra request văn bản tối thiểu; chưa xác nhận Gemini phân tích bằng chứng backup thành công.

## Kiểm thử và file thay đổi

Sửa `web/app/gemini_probe.py`, `web/tests/test_gemini_probe.py`; thêm tài liệu này và cập nhật liên kết/mô tả CLI trong `WEB-AI-TIMEOUT.md`. Không sửa provider web, settings thật, model, DB, timer hoặc tác vụ.

Kết quả cuối **29/29 ca đạt, 0,81 giây**: SDK thật qua MockTransport, key tổng hợp, không mạng/server. Có OK, khoảng trắng ngoài, chuỗi toàn khoảng trắng, chuỗi rỗng, không parts/candidates, thinking-only chứa chữ OK, thinking kèm đáp án, MAX_TOKENS có/không có OK, chặn prompt/candidate, mã lạ, nhiều candidates và CONTINUATION có token base64 hợp lệ chỉ một HTTP request. Xác nhận status từ HTTP hook, không dựng status/token khi thiếu, không lộ chuỗi bí mật tổng hợp và không thay đổi file/runtime test. Giữ các ca timeout, lỗi HTTP, cờ xác nhận và schema cũ.

[Log kiểm thử cuối](test-output/stage6-probe-output-tests.log), [Ruff/định dạng/dependency](test-output/stage6-probe-output-quality.log). Các lượt phát triển lỗi không tính là đạt; fixture continuation ban đầu dùng token không đúng base64 đã được sửa theo giao thức SDK. Không chạy lại bộ web/Bash/Chrome trong lượt này. Kết quả probe thật mới vẫn chờ người dùng chủ động chạy.
