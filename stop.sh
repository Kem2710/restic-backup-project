#!/usr/bin/env bash
# Only stop units created by this launcher; do not touch timers or other services.
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if (( $# )); then printf 'Usage: bash stop.sh\n' >&2; exit 64; fi
systemctl --user show-environment >/dev/null || { printf 'User systemd manager unavailable.\n' >&2; exit 69; }
settings=''
for label in web worker; do
    unit="backupctl-local-$label.service"
    load=$(systemctl --user show "$unit" -p LoadState --value)
    [[ $load != not-found ]] || continue
    transient=$(systemctl --user show "$unit" -p Transient --value)
    description=$(systemctl --user show "$unit" -p Description --value)
    [[ $transient == yes && $description == "backupctl local $label: $root" ]] || {
        printf 'Refusing to stop unrelated unit: %s\n' "$unit" >&2; exit 65;
    }
    if systemctl --user is-active --quiet "$unit"; then
        pid=$(systemctl --user show "$unit" -p MainPID --value)
        [[ $pid =~ ^[1-9][0-9]*$ && -r /proc/$pid/environ ]] || {
            printf 'Cannot verify the settings of %s.\n' "$unit" >&2; exit 70;
        }
        selected=$(tr '\0' '\n' < "/proc/$pid/environ" | sed -n 's/^BACKUPWEB_SETTINGS=//p')
        [[ -n $selected && ( -z $settings || $settings == "$selected" ) ]] || {
            printf 'Cannot verify shared settings for %s.\n' "$unit" >&2; exit 65;
        }
        settings=$selected
    fi
done
check_idle() {
    [[ -n $settings ]] || return 0
    BACKUPWEB_SETTINGS="$settings" PYTHONPATH="$root/web" "$root/web/.venv/bin/python" -c '
from app.deploy_user import runtime_status
from app.settings import load_settings
try:
    status = runtime_status(load_settings())
    if any(status["pending_jobs"].values()) or status["ai_running_before_deadline"]:
        raise SystemExit("Jobs or AI analysis are active; wait for them to finish before stopping.")
except SystemExit:
    raise
except Exception:
    raise SystemExit("Cannot check active jobs; services were not stopped.") from None
'
}
check_idle
for label in web worker; do
    unit="backupctl-local-$label.service"
    if [[ $(systemctl --user show "$unit" -p LoadState --value) == not-found ]]; then
        printf '%s: not running\n' "$unit"
        continue
    fi
    # Recheck after closing web to avoid interrupting a job that just arrived.
    [[ $label != worker ]] || check_idle
    systemctl --user stop "$unit"
    printf '%s: stopped\n' "$unit"
done
