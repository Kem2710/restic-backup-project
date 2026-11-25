#!/usr/bin/env bash
# Chủ động tạo demo bền vững. Chỉ dữ liệu giả mới, không sửa demo/cấu hình cũ.
# shellcheck disable=SC2016 # Dấu backtick là định dạng Markdown trong báo cáo.
set -Eeuo pipefail
umask 077
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
base_dir="$HOME/restic-backup-demos"
allow_jobs=false
while (( $# )); do
    case $1 in
        --help) printf 'Usage: bash scripts/prepare-web-demo.sh [--base-dir PATH] [--allow-backup-jobs]\n'; exit 0 ;;
        --base-dir) [[ $# -ge 2 ]] || exit 64; base_dir=$2; shift 2 ;;
        --allow-backup-jobs) allow_jobs=true; shift ;;
        *) printf 'Tham số không hợp lệ; dùng --help.\n' >&2; exit 64 ;;
    esac
done
[[ $base_dir == /* && ! $base_dir =~ [[:cntrl:]] ]] || { printf 'Cần đường dẫn tuyệt đối hợp lệ.\n' >&2; exit 65; }
account_home=$(realpath -e -- "$HOME")
base_dir=$(realpath -m -- "$base_dir")
[[ $base_dir == "$account_home/"* && $base_dir != "$root" && $base_dir != "$root/"* ]] || {
    printf 'Thư mục demo phải ở dưới home, ngoài project.\n' >&2; exit 65;
}
ancestor=$base_dir
while [[ $ancestor != / ]]; do
    if [[ -f $ancestor/.git || -f $ancestor/.git/HEAD ]]; then printf 'Không tạo runtime trong cây Git.\n' >&2; exit 65; fi
    ancestor=$(dirname -- "$ancestor")
done
for tool in restic jq od tr mktemp realpath; do command -v "$tool" >/dev/null || { printf 'Thiếu công cụ: %s\n' "$tool" >&2; exit 69; }; done
[[ -x $root/web/.venv/bin/python ]] || { printf 'Hãy tạo web/.venv và cài web/requirements.lock trước.\n' >&2; exit 69; }
if [[ -e $base_dir ]]; then
    [[ -d $base_dir && -O $base_dir && -w $base_dir ]] || { printf 'Không ghi được thư mục demo riêng.\n' >&2; exit 65; }
else mkdir -p -- "$base_dir"; fi
demo_dir=$(mktemp -d "$base_dir/demo-$(date +%Y%m%d-%H%M%S)-XXXXXX")
report="$demo_dir/DEMO-REPORT.md"
rc=0
trap 'rc=$?; printf "\nKết quả: **FAIL**, dòng %s, mã %s.\n" "$LINENO" "$rc" >> "$report"; printf "Demo chưa hoàn tất: %s\n" "$demo_dir" >&2; exit "$rc"' ERR
mkdir -p "$demo_dir/data" "$demo_dir/sample config" "$demo_dir/control" "$demo_dir/secure" "$demo_dir/restores" "$demo_dir/web-runtime"
export XDG_STATE_HOME="$demo_dir/state" XDG_CONFIG_HOME="$demo_dir/xdg-config"
ctl() { bash "$root/backupctl.sh" --config "$demo_dir/control/config.json" "$@"; }
printf 'Báo cáo giả lập, phiên bản 1\n' > "$demo_dir/data/report.txt"
printf 'Nội dung giả để diễn tập xóa nhầm\n' > "$demo_dir/data/deleted.txt"
printf 'mode=demo\n' > "$demo_dir/sample config/app.conf"
printf 'File tạm được loại trừ\n' > "$demo_dir/data/skip.tmp"
od -An -N32 -tx1 /dev/urandom | tr -d ' \n' > "$demo_dir/secure/password"
chmod 600 -- "$demo_dir/secure/password"
printf '# Báo cáo chuẩn bị dashboard demo\n\nThời gian: %s.\n\nWorkspace: `%s`.\n\nChỉ dữ liệu giả; không thay cấu hình mặc định, runtime/tài khoản cũ hoặc timer.\n' "$(date --iso-8601=seconds)" "$demo_dir" > "$report"
ctl configure --source "$demo_dir/data" --source "$demo_dir/sample config" \
    --repository "$demo_dir/repository" --password-file "$demo_dir/secure/password" \
    --restore-dir "$demo_dir/restores" --exclude-file "$root/config/excludes.txt" --max-backup-age-hours 48 >/dev/null
ctl init >/dev/null
ctl backup --json > "$demo_dir/control/backup-one.jsonl"
first_id=$(jq -er 'select(.message_type=="summary")|.snapshot_id' "$demo_dir/control/backup-one.jsonl")
printf 'Báo cáo giả lập, phiên bản 2 đã thay đổi\n' > "$demo_dir/data/report.txt"
rm -- "$demo_dir/data/deleted.txt"
printf 'mode=demo\nversion=2\n' > "$demo_dir/sample config/app.conf"
ctl backup --json > "$demo_dir/control/backup-two.jsonl"
second_id=$(jq -er 'select(.message_type=="summary")|.snapshot_id' "$demo_dir/control/backup-two.jsonl")
restic_bin=$(command -v restic)
jq -n --arg cli "$root/backupctl.sh" --arg config "$demo_dir/control/config.json" \
    --arg state "$demo_dir/state/backupctl" --arg runtime "$demo_dir/web-runtime" \
    --arg home "$account_home" --arg restic "$restic_bin" --argjson allow_jobs "$allow_jobs" \
    '{cli_path:$cli,bash_path:"/usr/bin/bash",restic_path:$restic,backup_config:$config,backup_state:$state,runtime_dir:$runtime,account_home:$home,origin:"http://127.0.0.1:8000",cookie_secure:false,allow_backup_jobs:$allow_jobs,backup_timeout_seconds:3600}' > "$demo_dir/web-runtime/settings.json"
chmod 600 -- "$demo_dir/web-runtime/settings.json"
printf '\n- Khởi tạo và hai lần sao lưu: PASS.\n- Snapshot thứ nhất: `%s`.\n- Snapshot thứ hai: `%s`.\n- Chưa tạo quản trị viên; chưa cài/bật timer; chưa kiểm tra khôi phục trong công cụ chuẩn bị này.\n- Kết quả: **PASS**.\n' "$first_id" "$second_id" >> "$report"
printf 'Workspace demo: %s\nSettings: %s\nBáo cáo: %s\n\n' "$demo_dir" "$demo_dir/web-runtime/settings.json" "$report"
printf 'Chạy các lệnh sau (cũng dùng khi mở terminal mới hoặc sau reboot):\n'
printf 'cd %q\nexport PYTHONPATH=%q\nexport BACKUPWEB_SETTINGS=%q\n' "$root" "$root/web" "$demo_dir/web-runtime/settings.json"
printf 'web/.venv/bin/python -m app.manage init-db\nweb/.venv/bin/python -m app.manage create-admin\nweb/.venv/bin/python -m app.manage serve\n'
printf '\nNhập mật khẩu quản trị kín khi được hỏi; không có tài khoản mặc định.\n'
printf 'Sau lần đầu, chỉ cần hai lệnh export, cd và serve; không tạo lại tài khoản/database.\nMở http://127.0.0.1:8000/dashboard\n'

if [[ $allow_jobs == true ]]; then
    printf '\nDemo mới đã bật allow_backup_jobs. Terminal thứ hai dùng cùng hai biến export và chạy:\n'
    printf 'web/.venv/bin/python -m app.manage worker\n'
fi
