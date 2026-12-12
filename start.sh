#!/usr/bin/env bash
# Start only this project's transient user services; never change the backup timer.
set -Eeuo pipefail
umask 077
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
pointer="${XDG_CONFIG_HOME:-$HOME/.config}/backupctl-console/settings-path"
settings=${BACKUPWEB_SETTINGS:-}
if (( $# )); then
    [[ $# == 2 && $1 == --settings ]] || { printf 'Usage: bash start.sh [--settings /absolute/settings.json]\n' >&2; exit 64; }
    settings=$2
elif [[ -z $settings && -f $pointer && ! -L $pointer ]]; then
    IFS= read -r settings < "$pointer" || true
fi
[[ $settings == /* && -f $settings && ! -L $settings ]] || {
    printf 'Supply an existing absolute settings path with --settings.\n' >&2; exit 64;
}
[[ -x $root/web/.venv/bin/python ]] || { printf 'Run bash setup.sh first.\n' >&2; exit 69; }
systemctl --user show-environment >/dev/null || { printf 'User systemd manager unavailable.\n' >&2; exit 69; }
origin=$(BACKUPWEB_SETTINGS="$settings" PYTHONPATH="$root/web" "$root/web/.venv/bin/python" -c '
from app.settings import load_settings
try:
    print(load_settings().origin)
except Exception:
    raise SystemExit("Cannot load settings; check its path and contents.") from None
')
[[ $origin == http://127.0.0.1:* ]] || {
    printf 'This local launcher requires an HTTP 127.0.0.1 origin with an explicit port.\n' >&2; exit 65;
}
web_unit=backupctl-local-web.service
worker_unit=backupctl-local-worker.service
started_web=0 started_worker=0
verify_unit() {
    local unit=$1 label=$2 load transient description pid
    load=$(systemctl --user show "$unit" -p LoadState --value)
    [[ $load != not-found ]] || return 1
    transient=$(systemctl --user show "$unit" -p Transient --value)
    description=$(systemctl --user show "$unit" -p Description --value)
    [[ $transient == yes && $description == "backupctl local $label: $root" ]] || {
        printf 'Unit collision: %s is not owned by this launcher.\n' "$unit" >&2; exit 65;
    }
    systemctl --user is-active --quiet "$unit" || { printf '%s is not active.\n' "$unit" >&2; exit 70; }
    pid=$(systemctl --user show "$unit" -p MainPID --value)
    [[ $pid =~ ^[1-9][0-9]*$ && -r /proc/$pid/environ ]] || { printf 'Cannot verify %s.\n' "$unit" >&2; exit 70; }
    tr '\0' '\n' < "/proc/$pid/environ" | grep -Fxq -- "BACKUPWEB_SETTINGS=$settings" || {
        printf '%s is running with different settings.\n' "$unit" >&2; exit 65;
    }
    return 0
}
rollback() {
    local rc=$?
    if (( rc != 0 )); then
        (( started_web == 0 )) || systemctl --user stop "$web_unit" || true
        (( started_worker == 0 )) || systemctl --user stop "$worker_unit" || true
    fi
}
trap rollback EXIT
start_unit() {
    local unit=$1 label=$2 command=$3
    systemd-run --user --quiet --collect --unit="$unit" \
      --description="backupctl local $label: $root" \
      --property="WorkingDirectory=$root" --property=UMask=0077 \
      --property=TimeoutStopSec=150 \
      /usr/bin/env -i "HOME=$HOME" "USER=$(id -un)" PATH=/usr/local/bin:/usr/bin:/bin \
      LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUNBUFFERED=1 "PYTHONPATH=$root/web" \
      "BACKUPWEB_SETTINGS=$settings" "XDG_RUNTIME_DIR=/run/user/$(id -u)" \
      "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus" \
      "$root/web/.venv/bin/python" -m app.manage "$command"
}
if ! verify_unit "$worker_unit" worker; then
    start_unit "$worker_unit" worker worker
    started_worker=1
fi
if ! verify_unit "$web_unit" web; then
    "$root/web/.venv/bin/python" -c '
import socket, sys
from urllib.parse import urlsplit
with socket.socket() as sock:
    try:
        sock.bind(("127.0.0.1", urlsplit(sys.argv[1]).port))
    except OSError:
        raise SystemExit("Local web port is already in use.") from None
' "$origin"
    start_unit "$web_unit" web serve
    started_web=1
fi
ready=0
for _ in {1..50}; do
    if curl --noproxy '*' --fail --silent --max-time 1 "$origin/healthz" >/dev/null; then ready=1; break; fi
    sleep 0.2
done
if (( ! ready )) || ! systemctl --user is-active --quiet "$web_unit" || ! systemctl --user is-active --quiet "$worker_unit"; then
    printf 'Web or worker did not start; inspect the user journal.\n' >&2
    exit 70
fi
if [[ ! -e $pointer && ! -L $pointer ]]; then
    mkdir -p -- "$(dirname -- "$pointer")"
    (set -o noclobber; printf '%s\n' "$settings" > "$pointer") || true
elif [[ -f $pointer ]] && [[ $(<"$pointer") != "$settings" ]]; then
    printf 'Note: existing default settings pointer was not changed.\n' >&2
fi
printf 'Web: %s/login\nWorker: active\nSettings: %s\n' "$origin" "$settings"
