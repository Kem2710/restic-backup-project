# Bản vá giản lược schema Gemini, giữ kiểm tra backend

Ngày 24/11/2026. Tiếp nối [chẩn đoán HTTP 400](WEB-AI-SCHEMA-DIAGNOSIS.md). Đây là bản vá request (yêu cầu gửi dịch vụ); chưa phải nghiệm thu Google đã chấp nhận schema mới.

## Căn cứ đã đối chiếu

Người dùng cung cấp kết quả API thật từ dashboard_synthetic: HTTP 400, INVALID_ARGUMENT, ClientError, `schema_complexity`, `category_source=message`, 10005 ms. Fingerprint request là `b2cbc60458d948c03cb16eaffba014639ea1466b84dcf55c5cb0260e81f77728`.

Đã kiểm tra bộ phân loại: schema_complexity chỉ được trả khi message/description khớp mẫu về schema/grammar quá phức tạp, quá lớn, quá sâu hoặc quá nhiều trạng thái. HTTP 400 hoặc chữ INVALID_ARGUMENT đơn thuần không đủ; test có ca dương và bốn ca âm. Không có message thô để đọc lại nguyên câu Google trả; kết quả thật này là bằng chứng người dùng cung cấp.

Dựng lại request tổng hợp cũ hoàn toàn ngoại tuyến với model gemini-3.1-flash-lite, 2048 token: SHA-256 **khớp chính xác** fingerprint trên. Không đọc key, settings hoặc DB đang dùng để thực hiện phép so sánh.

[Tài liệu GenerateContent](https://aistudio.google.com/docs/structured-output?generate-content=true#simplifying-complex-schemas) giải thích bounds mảng có thể nhân số trạng thái grammar (ngữ pháp ràng buộc sinh JSON). Có thể chuyển bounds sang mô tả và kiểm tra trong ứng dụng. Vì vậy bản vá tập trung vào bounds, giữ nguyên hình dạng kết quả.

## Hai schema có trách nhiệm riêng

- `AnalysisResult` trong `web/app/ai_schemas.py`: hợp đồng Pydantic nghiêm ngặt của backend, giữ nguyên.
- `provider_result_schema()` trong `services/ai_provider_schema.py`: tạo dict schema riêng cho Gemini, bỏ bounds khỏi grammar và thay bằng gợi ý số mục/số ký tự bằng tiếng Việt. Không sửa model hoặc schema kiểm tra backend.

| Thành phần | Schema Gemini mới | Backend |
|---|---|---|
| Kiểu object/array/string/boolean, tên trường, required | Giữ | Strict, không nhận sai kiểu/thiếu trường |
| additionalProperties=false | Giữ ở ba object | Không nhận trường lạ |
| Enum 7 suggested checks | Giữ | Literal/danh sách cho phép giữ nguyên |
| $defs/$ref | Giữ hai definition hữu hạn, ba tham chiếu, không đệ quy | Hợp đồng cũ |
| minItems/maxItems | Bỏ 9 ràng buộc grammar, thêm mô tả mềm | Giữ toàn bộ bounds mảng |
| minLength/maxLength | Bỏ 8 ràng buộc grammar, thêm mô tả mềm | Giữ toàn bộ bounds chuỗi |
| title | Bỏ 15 nhãn dư | Không đổi |
| Nhánh union/anyOf/oneOf | Không thêm | Không đổi |

Không inline tham chiếu để nhân bản cấu trúc, không bỏ enum nhỏ hoặc mở thêm trường. Không cần chuyển đổi đầu ra: JSON vẫn đúng cấu trúc cũ. Không tự thêm dữ liệu, E ID hoặc giá trị mặc định để ép kết quả hợp lệ.

Schema canonical (chuẩn hóa để so sánh) giảm từ **1724 xuống 1547 byte**. Thay đổi chính là bỏ bounds số lượng mảng khỏi grammar; không tạo số đo trạng thái giả hoặc khẳng định giảm byte bảo đảm Google chấp nhận.

## Kiểm tra backend tiếp tục cưỡng chế đầy đủ

`validate_output()` giữ kiểm tra byte limit, key/nội dung nguy hiểm và `AnalysisResult.model_validate_json`; không dùng schema provider giản lược để xác nhận kết quả.

| Dữ liệu | Giới hạn backend giữ nguyên |
|---|---|
| summary | 1–1600 ký tự |
| observations / possible_causes / suggested_checks | Tối đa 12 / 6 / 8 mục |
| text của quan sát/nguyên nhân | 1–1200 ký tự |
| purpose/expected của check | 1–800 ký tự |
| evidence_ids mỗi mục | 1–12 ID; mỗi ID phải có trong đầu vào |
| limitations | 1–8 chuỗi, mỗi chuỗi 1–1000 ký tự |

Giữ quy tắc check thuộc danh sách cho phép, không tạo nguyên nhân lỗi cho job thành công, thiếu bằng chứng phải có insufficient_evidence=true và possible_causes rỗng. Sai kiểu/trường, E bịa, nội dung nguy hiểm, quá bounds hoặc `ai_output_limit_bytes` vẫn bị từ chối bằng invalid_response, không lưu nội dung đó. Mô tả mềm chỉ hướng dẫn model, không thay validation; model vẫn có thể trả kết quả bị backend từ chối.

## Request dùng chung, fingerprint và lịch sử

`request_spec()` chọn schema provider mới cho response_json_schema. Provider, dashboard, preview và dashboard_synthetic probe cùng dùng hàm này. Test kiểm tra request **sau SDK** khớp schema/system instruction/nội dung trong preview, không chỉ dict trước SDK.

Với dữ liệu tổng hợp cố định và model/token trên:

| Request | Fingerprint |
|---|---|
| Cũ | `b2cbc60458d948c03cb16eaffba014639ea1466b84dcf55c5cb0260e81f77728` |
| Mới | `b8738cdeb57031cfed8a8b8eef0cd44949521d8df1a9bfa7cafa6779adac9a77` |

Hash analysis thật còn phụ thuộc bằng chứng/retry_of, không dùng hash probe làm fingerprint dashboard. Preview cũ bị 409 trước gửi vì schema đổi; cần mở preview mới sau nạp web. Prompt không đổi; schema mới đã được đưa vào hash request. Key/model/timeout/settings và cờ tắt retry/continuation giữ nguyên.

Không migration hoặc sửa request_json/fingerprint/error_code/result của analysis cũ. Test lịch sử xác nhận GET chỉ báo `response_json_schema` thay đổi, vẫn giữ lỗi/thời điểm/request cũ và không gọi provider. Danh sách field path chẩn đoán nhận cả schema backend và provider theo danh sách đóng, không xuất lỗi thô.

## File thay đổi và kết quả kiểm thử

- Mới `web/app/services/ai_provider_schema.py`: phép chiếu schema gọn.
- `services/ai_provider.py`: dùng schema provider trong request_spec; validation vẫn dùng AnalysisResult.
- `services/ai_error_details.py`: field allowlist nhận hai schema.
- Mới `web/tests/test_ai_provider_schema.py`: schema, classifier, bounds, kiểu/trường, byte limit, E ID/checks/quy tắc nghiệp vụ, wire/preview/fingerprint, chống trùng và lịch sử.
- `web/tests/test_gemini_dashboard_probe.py`: phép so sánh legacy chủ động dùng schema backend gốc, không nhầm với schema provider mới.
- Cập nhật tài liệu và liên kết; các báo cáo cũ là bằng chứng theo từng phiên bản.

Lượt cuối **168/168 ca đạt, 18,46 giây**, không skip/xfail: AI, hai probe, request diagnostics, schema mới, auth và trang. Key tổng hợp, SDK thật qua MockTransport và SQLite tạm; không mạng hoặc server/worker mới. Kiểm tra đầu ra hợp lệ được nhận, đầu ra sai/vượt bounds/E bịa/check sai/nguyên nhân sai vẫn bị chặn, chống gửi trùng và xử lý lỗi không suy giảm.

[Log 168 ca](test-output/stage6-provider-schema-tests.log), [Ruff/định dạng/dependency](test-output/stage6-provider-schema-quality.log), [so sánh schema/hash ngoại tuyến](test-output/stage6-provider-schema-comparison.json). Lượt trước 167 ca đạt; sau thêm ca lịch sử chạy lại cả nhóm 168 ca, không cộng các lượt thành tổng mới. Không chạy lại toàn bộ web/Bash/Chrome, không gọi Google thật. Mock không chứng minh Google đã chấp nhận schema mới.

## Người dùng chạy nghiệm thu thật đúng một lần

**Lệnh này gọi Gemini thật và có thể phát sinh chi phí; người phát triển chưa chạy bằng key thật.** Đợi lượt AI hiện tại kết thúc, chạy một lần, không đồng thời bấm dashboard hoặc chạy probe khác:

```bash
PYTHONPATH=/home/tranvanvu/restic-backup-project/web \
/home/tranvanvu/restic-backup-project/web/.venv/bin/python -m app.gemini_dashboard_probe \
  --settings /home/tranvanvu/restic-backup-demos/demo-20261124-093104-ObXYZy/web-runtime/settings.json \
  --allow-real-api
```

CLI nạp code mới ngay, **không cần restart web/worker để chạy probe**. Nó chỉ in JSON đã lọc, không key, text model, payload hoặc lỗi thô. Cung cấp dòng JSON kết quả.

- `outcome=success`, `result=validated_synthetic_analysis`: API thật đã trả kết quả tổng hợp qua validation ở lần đó; chưa phải phân tích job backup thật thành công.
- Tiếp tục schema_complexity: giữ JSON/fingerprint mới, không gọi lặp; bản vá chưa được Google xác nhận thành công.
- invalid_response: kết quả không qua backend validation; không sửa thành success hoặc nới kiểm tra.

Để dashboard nạp schema mới: người dùng đợi AI kết thúc, Ctrl+C đúng terminal `app.manage serve`, chạy lại bằng settings cũ và log riêng theo [hướng dẫn nạp web](WEB-AI-SCHEMA-DIAGNOSIS.md#nạp-bản-vá-web-khi-cần). **Giữ worker đang chạy**, không migration/admin/demo mới. Mở preview mới trước lần gửi dashboard, không sửa analysis cũ. Lượt phát triển không tự restart hoặc gửi thay người dùng.
