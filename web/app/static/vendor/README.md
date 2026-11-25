# Tài nguyên giao diện phục vụ local

Giao diện không gọi CDN khi chạy. Các tệp thư viện được lưu nguyên bản, giữ giấy phép:

- **Bootstrap 5.3.9**: `bootstrap/bootstrap.min.css`, `bootstrap/bootstrap.bundle.min.js`, giấy phép MIT tại `bootstrap/LICENSE`. Nguồn bản phân phối: https://github.com/twbs/bootstrap/releases/tag/v5.3.9, bản tải CSS/JS từ jsDelivr cùng phiên bản. Không cần npm/Node để build.
- **Popper 2.11.8** đi kèm Bootstrap bundle: giữ nguyên giấy phép MIT tại `bootstrap/LICENSE-Popper`, từ https://github.com/floating-ui/floating-ui/blob/v2.11.8/LICENSE.md.
- **Noto Sans**, bản Regular và SemiBold: từ gói `fonts-noto-core` trên môi trường Ubuntu phát triển, đủ ký tự tiếng Việt; giấy phép/thông báo bản quyền upstream và gói được giữ nguyên tại `fonts/LICENSE`. Nguồn dự án: https://github.com/notofonts/latin-greek-cyrillic. Không tải font từ mạng khi mở trang.
- **Icon SVG** của project: `../icons.svg`, `../favicon.svg`, `../check.svg`, `../chevron.svg` là tài nguyên vector viết cho giao diện này, không cần thư viện icon/font icon khác.

CSP (chính sách bảo mật nội dung) giữ `img-src 'self'`; CSS riêng thay icon data URI mặc định của checkbox/select Bootstrap bằng SVG local. Không sửa giấy phép để Việt hóa; chỉ tài liệu mô tả do project viết dùng tiếng Việt.
