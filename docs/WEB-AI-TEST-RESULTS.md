# Kết quả nghiệm thu AI hỗ trợ phân tích sự cố — đợt 6

Ngày **24/11/2026**, Asia/Ho_Chi_Minh. [Thiết kế, quyền, migration, key/model và vận hành](WEB-AI.md). AI chỉ hỗ trợ nhận định; không có tool hoặc thao tác tự sửa hệ thống.

Báo cáo này lưu kết quả nghiệm thu ban đầu. Sau lần người dùng thử Gemini thật, có [báo cáo chẩn đoán và bản vá log vòng đời](WEB-AI-DIAGNOSIS.md), kèm log kiểm thử riêng; không cộng kết quả chẩn đoán vào lượt 169 ca bên dưới.

## Bảo toàn và bằng chứng đầu vào

- Đọc code/tài liệu settings, auth, schema/jobs, worker/audit/diagnostics, migration và UI đợt 1–5. Không có AGENTS.md áp dụng được tìm thấy. `git status --short` báo `fatal: not a git repository (or any of the parent directories): .git`; không reset/clean/init/commit/push.
- Bản đối chiếu **chỉ mã nguồn/tài liệu** tại `/tmp/backupctl-ai-baseline.klg48wpt`, không sao chép runtime/settings/key/password/DB hoặc kho người dùng.
- Log nền có sẵn được xác minh: **138 web đạt**, 698,45 giây; **46 nhóm Bash đạt** ở đợt 5. Đây là log nền đã lưu, không nhận là chạy lại trước sửa đợt 6.
- Kiểm tra tiến trình trước khi làm không có pytest/server/worker đang chạy; không chạy trùng bộ. Không dừng Chrome/terminal hoặc tiến trình người dùng.
- Chỉ đọc SQLite thực đang dùng bằng `mode=ro`, chọn loại/trạng thái/mã và danh sách khóa summary/diagnostics. Schema 5; tác vụ cũ có bộ đếm và `raw_output_stored=false`, không có raw stdout/stderr để đọc lại. Không in secret/settings hoặc đọc password file.
- Không tự migration DB thật, sửa settings/bật AI, tạo lại demo/database/admin, bật/tắt/ghi đè timer/service hoặc tác động kho đang dùng. Bối cảnh chính sách 48/7/7/4/6, bốn snapshot và timer tắt do người dùng cung cấp không bị thay đổi để tạo lỗi mẫu.

## Các lượt đã hoàn tất và lượt nghiệm thu cuối

| Lượt | Kết quả thực tế |
|---|---|
| Nhóm AI/Restic/Chrome/auth/adapter sau hoàn thiện chức năng | **62 đạt**, 62,29 giây; provider giả, không skip/xfail |
| Backend AI cuối, có kiểm tra mất phản hồi | **29 đạt**, 12,27 giây; không gọi Gemini |
| Chrome cuối sau chỉnh ảnh/CSP/responsive và màu nút disabled | **1 đạt**, **18,85 giây**; provider giả, chạy riêng sau lượt đầy đủ |
| **Toàn bộ web đợt 1–6** | **169/169 đạt**, không skip/xfail, **747,65 giây** |
| **Bash cuối** | **46 nhóm đạt**: 27 tích hợp + 17 trạng thái + 2 demo; bash -n 18 file, ShellCheck đạt |

Ruff đạt, **55 file Python** đúng định dạng và `pip check` không có dependency lỗi. Cảnh báo cache pip không ghi được chỉ làm tắt cache, không phải dependency hỏng.

Bộ web đầy đủ gồm **169 ca**, giữ 138 ca cũ và thêm 31 ca. Các lượt phát triển bị lỗi không được tính là đạt. Khi hoàn thiện fixture đã sửa cách đọc kết quả helper restore dạng dict; khi chờ CSS đã thay `wait_for_function` dạng chuỗi gây lỗi CSP bằng kiểm tra thuộc tính DOM từ Playwright, không thêm `unsafe-eval`, không tăng timeout hoặc giảm kiểm tra. Cũng có đối chiếu định dạng lỗi JSON Restic thật trước sửa parser, không giả định error có errno dạng số.

Log nguyên bản: [web đầy đủ](test-output/stage6-web.log), [nhóm 62 ca](test-output/stage6-related.log), [29 ca AI cuối](test-output/stage6-ai.log), [Chrome cuối](test-output/stage6-browser.log), [Ruff/định dạng/dependency](test-output/stage6-quality.log), [Bash cuối](test-output/stage6-bash.log). Không cộng các lượt chạy lại để tăng số ca.

Kiểm tra tài liệu cuối: **18 file Markdown, 82 khối Bash**, cú pháp và liên kết nội bộ không lỗi. [Kết quả kiểm tra](test-output/stage6-documentation.json). Sau nghiệm thu không còn pytest hoặc server/worker thử nghiệm bị bỏ lại.

Lệnh nghiệm thu từ gốc project:

```bash
web/.venv/bin/python -m pytest -c web/pyproject.toml -q
bash scripts/verify.sh
web/.venv/bin/ruff check web/app web/tests
web/.venv/bin/ruff format --check web/app web/tests
web/.venv/bin/python -m pip check
```

SDK **google-genai 3.6.1** được cài trong `web/.venv` từ gói chính thức. Giữ nguyên **34 phiên bản dependency cũ**, thêm 15 gói, tổng lock 49 gói. SDK thêm `httpx2`, nên Starlette sử dụng transport này và cảnh báo HTTPX cũ không còn xuất hiện trong các lượt mới; không tắt cảnh báo bằng filter để vượt kiểm thử. Không cài vào Python hệ thống hoặc thêm framework frontend/agent. Giữ giấy phép thư viện.

## Phạm vi kiểm thử backend

| Nhóm | Bằng chứng đã kiểm tra |
|---|---|
| Xác thực/quyền | Chưa login 401; AI mặc định false dù quyền khác bật; thiếu CSRF/Origin sai 403; JSON có command hoặc trường lạ 422 |
| Key | Thiếu file không gọi provider; quyền 644/symlink bị từ chối; key giả không có trong payload, DB response, lỗi hoặc môi trường subprocess Bash |
| Dữ liệu gửi | Allowlist số/bool/enum; bỏ chuỗi secret/log/settings/path; prompt injection trong trường lạ không lọt vào đầu vào AI; không lấy audit của job khác |
| Job cũ ít dữ liệu | Không có diagnostics/log thô vẫn có preview với nhãn thiếu dữ liệu; không cho model nêu nguyên nhân cụ thể chỉ từ mã/byte count |
| Audit đúng tương quan | Chỉ lấy trường đóng từ event end đúng correlation/action/config/kho/mã thoát; detail chứa secret/chỉ dẫn không được gửi |
| Xác nhận bất biến | Đầu vào có bằng chứng, chỉ dẫn, schema, model và token limit; dữ liệu/model/giới hạn đổi làm fingerprint cũ bị từ chối |
| Gửi trùng | Cùng key trả cùng lượt; khác key cùng job/fingerprint không gọi thêm. Bốn reserve đồng thời chỉ một lượt được cấp quyền gọi provider |
| Tách khỏi worker | Khi AI đang chờ, vẫn lấy được lease worker và khóa chia sẻ config; không giữ khóa kho/config trong lúc provider chờ |
| Giới hạn | Có giới hạn đồng thời và số lượt/giờ trong DB; kết quả quá byte limit bị từ chối; schema giới hạn chuỗi/mảng và token output |
| SDK thực, transport giả | Kiểm tra constructor/config với key giả, endpoint Google cố định, API v1, model phía server, JSON Schema, không tools/function calling và retry attempts=1; không gọi mạng |
| Lỗi dịch vụ | Fake network/quota/key rejected và mock lỗi SDK 400/429/ReadTimeout được ánh xạ an toàn; không lưu exception/response body hoặc thay job gốc |
| Output | JSON sai, trường lạ, E bịa, key lộ, lệnh nguy hiểm, phần trăm tự đặt hoặc giả thuyết khi thiếu dữ liệu bị từ chối; mô tả Restic hợp lệ không bị nhận nhầm là lệnh |
| Timeout/hủy | Fake provider chờ vượt timeout thực của ứng dụng hoặc bị hủy chuyển lỗi/gián đoạn; không tự gọi lại |
| Mất phản hồi/crash mô phỏng | Seed một lượt running quá deadline; GET diễn giải gián đoạn nhưng không ghi DB/call; bản xác nhận cũ không gọi lại. Chỉ preview/xác nhận retry mới tạo lượt mới và ghi nhận gián đoạn cũ |
| Xem kết quả cũ | AI tắt vẫn đọc được phân tích đã lưu; bằng chứng hiện tại đổi có cảnh báo, không lặng lẽ thay kết quả cũ |
| Migration | Tạo trạng thái schema 5 trong DB tạm bằng cách bỏ riêng hai bảng AI mới còn trống; migrate hai lần, giữ nguyên hàng/DDL admin/session/rate-limit/worker và cả ba bảng jobs cũ. Code migration production chỉ thêm bảng/index/phiên bản |

Structured output và mã E hợp lệ vẫn không chứng minh nhận định đúng. Các kiểm thử không đo hoặc dựng tỷ lệ chính xác của Gemini, không nhận provider giả là model thật.

## Tình huống biết nguyên nhân và Restic thật

| Tình huống | Loại dữ liệu | Kết quả/giới hạn |
|---|---|---|
| File không đọc được | **Restic 0.18.1 thật**, file giả trong nguồn `/tmp`, mode 000 do test tạo và hoàn nguyên trong finally | Backup qua worker thật trả 3/incomplete; JSON error trên stderr được lọc thành `source_permission_denied`; không lưu path/message. AI chỉ nhận tín hiệu và dữ liệu cho phép |
| AI mất mạng sau job incomplete | Provider **giả** báo network trên bằng chứng từ Restic thật | Chỉ phân tích thất bại, job gốc vẫn incomplete |
| Backup/restore sau AI lỗi | Bash/worker/Restic **thật** trên cùng runtime test riêng | Backup tiếp theo hoàn tất, restore có verify, SHA-256 report khớp bản kỳ vọng; không bị hàng đợi AI chặn |
| Sai key/quota/network/timeout/JSON/E không tồn tại | Provider/transport **giả** có nguyên nhân biết trước | Mã lỗi an toàn, không thay kết quả backup, không tự retry hoặc dựng phân tích mẫu thành Gemini thật |
| Raw log chứa chỉ dẫn/secret/path | **Mô phỏng** dữ liệu lịch sử trong SQLite/audit tạm | Trường lạ/chỉ dẫn không xuất hiện trong dữ liệu gửi; chỉ audit đúng job và trường đóng được nhận |
| Thiếu chẩn đoán của job cũ | **Mô phỏng** job không diagnostics, phản ánh hạn chế đã thấy trong DB thật | Hiển thị thiếu dữ liệu, không suy ra nguyên nhân cụ thể |
| AI tắt | Quyền/settings **giả** trong TestClient; mặc định production cũng false | POST chặn, đọc kết quả cũ được; bộ hồi quy giữ backup/restore/check hoạt động khi AI mặc định tắt |

Đối chiếu native JSON còn được thực hiện bằng một lệnh CLI trên chính kho test tạm, không trên demo thật: lỗi nằm ở stderr với `error.message="open <item>: permission denied"`, không có errno số trong format 0.18.1. Parser mới hỗ trợ đúng format đó và không chấp nhận summary từ stderr. Bộ kiểm thử cũ về stdout/stderr lớn, secret, timeout và backup/restore vẫn được giữ nguyên.

## Chrome, UI và ảnh

Chrome thật qua Playwright, HTTP server/SQLite thật, provider giả chỉ gắn trong module server test; production không có setting chọn fake. Không dùng profile cá nhân hoặc Gemini API thật.

Đã kiểm tra:

- Job cũ nằm ngoài trang đầu danh sách: liên kết quay lại vẫn mở **đúng job** bằng truy vấn chi tiết riêng.
- Mở trang/preview không gọi provider. JSON mặc định thu gọn, có cảnh báo gửi ngoài và loại dữ liệu bị loại trừ.
- Double-click chỉ một lần provider; trạng thái chờ là request thật đang đợi fake provider, không có phần trăm/giai đoạn/typing giả.
- Kết quả được lưu, nhãn **Provider giả · kiểm thử**, hệ thống/AI tách rõ, thiếu dữ liệu và giả thuyết có dẫn mã E.
- Bàn phím Enter trên mã E dẫn tới đúng bằng chứng; HTML `<img onerror>` từ fake output chỉ là text, không tạo img hoặc thực thi script.
- UI lỗi network, quota, invalid response và timeout đi qua backend/provider giả. Key missing và AI disabled được mô phỏng HTTP riêng cho UI; kiểm tra backend thiếu key/quyền tắt nằm trong TestClient thật.
- 1366×768 và 390×844, không tràn ngang; chờ sidebar thu gọn theo CSS, không nới CSP. Nút gửi disabled vẫn có chữ tương phản rõ khi thiếu key hoặc đang chờ. Đã xem ảnh và sửa artifact chụp fixed sidebar khi còn scroll, ẩn skip-link bằng clip khi chưa focus nhưng giữ Tab hoạt động.
- Không có pageerror/console error trong lượt Chrome đạt. Không nhận đây là kiểm thử mọi browser, thiết bị hoặc công cụ đọc màn hình.

Ảnh dùng dữ liệu riêng và **provider giả**:

- [Xác nhận](screenshots/ai-confirmation.png), [đang xử lý](screenshots/ai-processing.png).
- [Kết quả thiếu dữ liệu](screenshots/ai-result-insufficient.png), [kết quả có bằng chứng mô phỏng](screenshots/ai-result-with-evidence.png), [mobile](screenshots/ai-result-mobile.png).
- [Lỗi mạng](screenshots/ai-error-network.png), [quota](screenshots/ai-error-quota.png), [phản hồi sai](screenshots/ai-error-invalid.png), [timeout](screenshots/ai-error-timeout.png).
- [Chưa có key — UI mô phỏng HTTP](screenshots/ai-key-missing.png), [AI tắt — UI mô phỏng HTTP](screenshots/ai-disabled.png).

Ảnh không có key thật, session hoặc settings; không chụp kết quả giả rồi nhận là Gemini thật.

## File thay đổi

| Phần | File |
|---|---|
| AI mới | `web/app/ai_schemas.py`, `services/ai_evidence.py`, `services/ai_provider.py`, `services/ai_analysis.py`, `routes/ai.py` |
| Lưu trữ/quyền | `web/app/models.py`, `migrations.py`, `settings.py`, `manage.py`, `main.py`; schema 6 chỉ bổ sung AI |
| Chẩn đoán | `web/app/worker.py`, `job_schemas.py`; tín hiệu đóng từ buffer stderr riêng có giới hạn, giữ cơ chế chứng thực kết quả cũ |
| Giao diện | Mới `web/app/static/ai.js`; `static/console.css`, `static/jobs.js`, `static/dashboard.js`, `static/api.js`, `routes/pages.py`, `templates/dashboard.html` |
| Kiểm thử | Mới `web/tests/test_ai.py`, `test_ai_real.py`, `test_ai_browser.py`, `ai_browser_server.py`; không bỏ các ca cũ |
| Dependency/mẫu | `web/pyproject.toml` phiên bản 0.6.0, `web/requirements.lock`, `web/settings.example.json` |
| Tài liệu | `README.md`, `web/README.md`, `docs/WEB-AI.md`, báo cáo này, `DASHBOARD.md`, `REFERENCES.md`, ghi chú cập nhật trong `WEB-JOBS.md`, `WEB-RESTORE.md`, `WEB-MANAGEMENT.md`; ảnh AI và log kiểm thử |

Không sửa code Bash hoặc unit timer/service thật trong đợt này; không sửa giấy phép/tài liệu dependency. Các bản ghi fixture tổng hợp chỉ dùng kiểm thử, không sửa lịch sử của demo người dùng.

## Phần chưa kiểm chứng và bàn giao

**Chưa nghiệm thu Gemini thật.** Không có key thật được cung cấp và không tự tìm key hoặc gọi dịch vụ để chụp ảnh. Constructor và cấu hình SDK đã kiểm tra không gửi request, còn thành công/lỗi/quota của model thật cần người dùng tự xác nhận theo [WEB-AI.md](WEB-AI.md).

Chưa kiểm tra mọi model/mạng/quota/proxy/TLS, mất điện hoặc crash ở mọi thời điểm. Trạng thái mất phản hồi không chứng minh dịch vụ chưa tính phí; không tự retry. Kiểm tra schema/blacklist không bảo đảm nội dung nhận định đúng. Lịch systemd đợt này vẫn chỉ hồi quy bằng mock, không chứng minh timer thật chạy.

Không tự nâng DB, đổi settings hoặc bật AI trên demo/admin đang dùng. Lệnh backup DB/migration/chạy lại, tự tạo key kín, chọn model và các kịch bản thành công/lỗi/ít dữ liệu/mất mạng/AI tắt được viết tại [hướng dẫn vận hành](WEB-AI.md). Tắt quyền AI để ngừng tính năng, giữ dữ liệu cũ; không hạ schema hoặc tạo lại admin.
