#!/usr/bin/env bash
# Demo cô lập: chỉ dữ liệu giả, không cài/bật/thay lịch timer thật.
# shellcheck disable=SC2016 # Backticks below are literal Markdown, not shell code.
set -Eeuo pipefail
umask 077
if (( $# )); then printf 'Usage: bash scripts/demo.sh\n' >&2; exit 64; fi
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
demo_dir=$(mktemp -d /tmp/backupctl-demo.XXXXXX)
export XDG_CONFIG_HOME="$demo_dir/xdg-config" XDG_STATE_HOME="$demo_dir/state"
report="$demo_dir/DEMO-REPORT.md"
ctl() { bash "$root/backupctl.sh" --config "$demo_dir/config.json" "$@"; }
demo_failed() {
    local rc=$1 line=$2
    trap - ERR
    printf '| Lỗi tại dòng %s | FAIL, mã %s |\n\nKết quả: **FAIL**. Dữ liệu được giữ tại `%s`. Không có timer nào bị thay đổi.\n' "$line" "$rc" "$demo_dir" >> "$report"
    printf 'Demo FAIL (exit %s). Báo cáo: %s\n' "$rc" "$report" >&2
    exit "$rc"
}
trap 'demo_failed "$?" "$LINENO"' ERR
{
    printf '# Báo cáo diễn tập sao lưu và khôi phục\n\n'
    printf 'Design and Implementation of an Automated Backup and Recovery System on Ubuntu Linux Using Restic.\n\n'
    printf 'Thiết kế và triển khai hệ thống sao lưu, khôi phục tự động trên Ubuntu Linux sử dụng Restic.\n\n'
    printf 'Thời gian bắt đầu: %s.\n\n' "$(date --iso-8601=seconds)"
    printf 'Môi trường: `%s`; Bash `%s`; `%s`; `%s`.\n\n' "$(uname -srm)" "$BASH_VERSION" "$("${BACKUPCTL_RESTIC:-restic}" version)" "$(jq --version)"
    printf 'Dữ liệu kết quả: `%s`. Cấu hình: `%s/config.json`.\n\n' "$demo_dir" "$demo_dir"
    printf 'Snapshot là bản ghi dữ liệu tại một thời điểm. Manifest là danh sách file kèm mã băm SHA-256 để đối chiếu toàn vẹn. Các manifest kỳ vọng nằm ngoài nguồn và được cố định trước khi khôi phục.\n\n'
    printf 'Backup là sao lưu, restore là khôi phục; latest chỉ snapshot mới nhất toàn kho. State là thư mục trạng thái riêng; audit là nhật ký tác vụ; status là báo cáo trạng thái; retention là chính sách giữ bản sao. Fixture là dữ liệu giả lập; offline là kiểm tra không cần trình quản lý systemd hoạt động. Service là đơn vị thực thi, timer là đơn vị đặt lịch, unit là tên chung của đơn vị systemd. PASS/FAIL lần lượt là đạt/không đạt.\n\n'
    printf '| Bước | Kết quả |\n|---|---|\n'
} > "$report"
printf 'Demo workspace: %s\nBáo cáo: %s\n' "$demo_dir" "$report"
step() { local label=$1; shift; "$@"; printf '| %s | PASS |\n' "$label" >> "$report"; }
verify_presence() {
    [[ -f $demo_dir/restore\ old$demo_dir/data/deleted.txt && ! -e $demo_dir/restore\ latest$demo_dir/data/deleted.txt ]]
    [[ ! -e $demo_dir/restore\ old$demo_dir/data/skip.tmp && ! -e $demo_dir/restore\ latest$demo_dir/data/skip.tmp ]]
}
verify_manifest() { (cd -- "$1"; sha256sum --check "$2"); }
query_status() {
    local state=$1 output=$2 rc=0
    XDG_STATE_HOME="$state" ctl status --json > "$output" || rc=$?
    [[ $rc == 0 || $rc == 70 ]] || return "$rc"
    jq -e '.repository.accessible and .latest_matching_snapshot!=null' "$output" >/dev/null
}
mkdir -p "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/secure" "$demo_dir/expected/v1" "$demo_dir/expected/v2"
printf 'Report version 1\n' > "$demo_dir/data/report.txt"
printf 'Recover this deleted file\n' > "$demo_dir/data/deleted.txt"
printf 'Temporary, excluded\n' > "$demo_dir/data/skip.tmp"
printf 'setting=initial\n' > "$demo_dir/sample config/app.conf"
cp -a "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/expected/v1/"
(cd "$demo_dir/expected/v1"; sha256sum data/report.txt data/deleted.txt 'sample config/app.conf') > "$demo_dir/expected-v1.sha256"
od -An -N32 -tx1 /dev/urandom | tr -d ' \n' > "$demo_dir/secure/password"
chmod 600 "$demo_dir/secure/password"
step 'Tạo cấu hình và state riêng, hai nguồn gồm đường dẫn có dấu cách' ctl configure \
    --source "$demo_dir/data" --source "$demo_dir/sample config" \
    --repository "$demo_dir/repository" --password-file "$demo_dir/secure/password" \
    --restore-dir "$demo_dir/restores" --exclude-file "$root/config/excludes.txt"
step 'Khởi tạo kho tạm bằng Restic thật' ctl init
ctl backup --json > "$demo_dir/backup-one.jsonl"
old_id=$(jq -er 'select(.message_type=="summary")|.snapshot_id' "$demo_dir/backup-one.jsonl")
printf '| Backup phiên bản 1 | PASS, snapshot `%s` |\n' "$old_id" >> "$report"
printf 'Report version 2, changed\n' > "$demo_dir/data/report.txt"
rm -- "$demo_dir/data/deleted.txt"
printf 'setting=changed\n' > "$demo_dir/sample config/app.conf"
cp -a "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/expected/v2/"
(cd "$demo_dir/expected/v2"; sha256sum data/report.txt 'sample config/app.conf') > "$demo_dir/expected-v2.sha256"
ctl backup --json > "$demo_dir/backup-two.jsonl"
new_id=$(jq -er 'select(.message_type=="summary")|.snapshot_id' "$demo_dir/backup-two.jsonl")
printf '| Sửa/xóa file giả và backup phiên bản 2 | PASS, snapshot `%s` |\n' "$new_id" >> "$report"
ctl snapshots
ctl ls --snapshot "$old_id"
step 'Khôi phục snapshot cũ vào đích mới' ctl restore --snapshot "$old_id" --target "$demo_dir/restore old"
step 'Khôi phục latest vào đích mới' ctl restore --snapshot latest --target "$demo_dir/restore latest"
step 'SHA-256 bản cũ khớp manifest phiên bản 1' verify_manifest "$demo_dir/restore old$demo_dir" "$demo_dir/expected-v1.sha256"
step 'SHA-256 bản mới khớp manifest phiên bản 2' verify_manifest "$demo_dir/restore latest$demo_dir" "$demo_dir/expected-v2.sha256"
step 'File xóa nhầm có ở bản cũ, vắng ở bản mới; file tạm bị loại' verify_presence
step 'Khôi phục riêng thư mục cấu hình mẫu' ctl restore --snapshot latest --target "$demo_dir/selected config" --path "$demo_dir/sample config"
step 'Đối chiếu cấu hình khôi phục riêng với bản kỳ vọng mới' cmp "$demo_dir/expected/v2/sample config/app.conf" "$demo_dir/selected config$demo_dir/sample config/app.conf"
step 'Status tổng hợp xuất JSON, vẫn đọc được kho khi systemd không sẵn sàng' query_status "$demo_dir/state" "$demo_dir/status.json"
step 'Backup mới có bằng chứng được nhận diện fresh' jq -e '.freshness.state=="fresh"' "$demo_dir/status.json"
# Quá hạn được mô phỏng trên bản sao log trong state RIÊNG của demo, không chỉnh
# đồng hồ hoặc log thật. Báo cáo ghi rõ đây là fixture (dữ liệu kiểm thử giả lập).
mkdir -p "$demo_dir/overdue-state/backupctl"
old_time=$(date --date='72 hours ago' --iso-8601=seconds)
jq -c --arg timestamp "$old_time" 'if .action=="backup" then .timestamp=$timestamp else . end' \
    "$demo_dir/state/backupctl/events.jsonl" > "$demo_dir/overdue-state/backupctl/events.jsonl"
step 'Đọc status từ bản sao audit dùng riêng để mô phỏng quá hạn' query_status "$demo_dir/overdue-state" "$demo_dir/status-overdue.json"
step 'Fixture 72 giờ vượt ngưỡng 48 giờ được nhận diện overdue' jq -e '.freshness.state=="overdue" and any(.warnings[]; .code=="backup_overdue")' "$demo_dir/status-overdue.json"
step 'Retention chỉ xem trước, không xóa snapshot' ctl retention --dry-run
step 'Kiểm tra toàn bộ dữ liệu kho tạm' ctl check --read-data
ctl stats
ctl logs --lines 12
if command -v systemd-analyze >/dev/null; then
    step 'Kiểm tra cú pháp unit offline, không cài/bật timer' ctl schedule render --output "$demo_dir/systemd-preview"
    cat "$demo_dir/systemd-preview/backupctl.timer"
else printf '| Kiểm tra cú pháp unit offline | CHƯA KIỂM THỬ: thiếu systemd-analyze |\n' >> "$report"; fi
{
    printf '\n## Đối chiếu mã băm\n\n| Bản | File | SHA-256 kỳ vọng | SHA-256 khôi phục | Kết quả |\n|---|---|---|---|---|\n'
    for version in v1 v2; do
        if [[ $version == v1 ]]; then restored="$demo_dir/restore old$demo_dir"; files=(data/report.txt data/deleted.txt 'sample config/app.conf')
        else restored="$demo_dir/restore latest$demo_dir"; files=(data/report.txt 'sample config/app.conf'); fi
        for file in "${files[@]}"; do
            expected_hash=$(sha256sum < "$demo_dir/expected/$version/$file"); actual_hash=$(sha256sum < "$restored/$file")
            [[ $expected_hash == "$actual_hash" ]]
            printf '| %s | `%s` | `%s` | `%s` | PASS |\n' "$version" "$file" "${expected_hash%% *}" "${actual_hash%% *}"
        done
    done
    printf '\n## Diễn giải status và phần chưa kiểm thử\n\n'
    printf 'Bản sao mới: `fresh`. Mẫu audit riêng lùi 72 giờ: `overdue`; đây là dữ liệu mô phỏng, không chứng minh bản sao thật đã 72 giờ tuổi. `incomplete` không được tính là backup đầy đủ. Mất log hoặc snapshot ngoài ứng dụng có thể cho `unknown/unverified`.\n\n'
    printf 'Systemd trong lần chạy này: `%s`, timer `%s`, service `%s`. Unit là phạm vi chung của người dùng, chưa chứng minh trỏ tới cấu hình demo.\n\n' \
        "$(jq -r '.systemd.manager' "$demo_dir/status.json")" "$(jq -r '.systemd.timer.state // "unknown"' "$demo_dir/status.json")" "$(jq -r '.systemd.service.state // "unknown"' "$demo_dir/status.json")"
    printf 'Chưa kiểm thử: timer kích hoạt thực tế, logout/boot, ổ ngoài thật, mất điện, dữ liệu cá nhân hay database đang chạy. Demo không cài/bật/thay lịch timer. Không chứa mật khẩu trong báo cáo.\n\n'
    printf 'Thời gian kết thúc: %s. Kết quả: **PASS**.\n' "$(date --iso-8601=seconds)"
} >> "$report"
printf '\nDemo PASS. Synthetic data retained at: %s\nNo timer was installed or enabled.\nBáo cáo: %s\n' "$demo_dir" "$report"
printf 'Inspect again:\n  XDG_STATE_HOME=%q bash %q --config %q status\n' "$demo_dir/state" "$root/backupctl.sh" "$demo_dir/config.json"
