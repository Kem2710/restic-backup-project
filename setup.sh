#!/usr/bin/env bash
# Installs dependencies without touching an existing backup, database or service.
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if (( $# )); then printf 'Usage: bash setup.sh\n' >&2; exit 64; fi
if (( EUID == 0 )); then printf 'Run as the normal application user, not root.\n' >&2; exit 64; fi

packages=()
for pair in 'restic:restic' 'jq:jq' 'flock:util-linux' 'python3:python3' 'systemctl:systemd' 'systemd-run:systemd' 'systemd-analyze:systemd' 'curl:curl' 'realpath:coreutils' 'sha256sum:coreutils' 'find:findutils' 'sed:sed' 'grep:grep'; do
    command -v "${pair%%:*}" >/dev/null || packages+=("${pair#*:}")
done
if ! command -v python3 >/dev/null || ! python3 -c 'import ensurepip' >/dev/null 2>&1; then
    packages+=(python3-venv)
fi
if (( ${#packages[@]} )); then
    if ! command -v apt-get >/dev/null || ! command -v sudo >/dev/null; then
        printf 'Missing packages: %s. Install them with your system package manager.\n' "${packages[*]}" >&2
        exit 69
    fi
    if [[ ! -t 0 ]] && ! sudo -n true 2>/dev/null; then
        printf 'Sudo authentication required to install: %s\n' "${packages[*]}" >&2; exit 69
    fi
    sudo apt-get update
    sudo apt-get install -y "${packages[@]}"
fi
if command -v systemctl >/dev/null; then
    for unit in backupctl-local-web.service backupctl-local-worker.service backupctl-web.service backupctl-worker.service; do
        if systemctl --user is-active --quiet "$unit" 2>/dev/null; then
            printf 'Stop the running web and worker before changing dependencies (%s is active).\n' "$unit" >&2
            exit 75
        fi
    done
fi
python="$root/web/.venv/bin/python"
if [[ ! -x $python ]] || ! "$python" -m pip --version >/dev/null 2>&1; then
    if [[ -L $root/web/.venv || ( -e $root/web/.venv && ! -d $root/web/.venv ) ]]; then
        printf 'Existing web/.venv is not a regular directory; refusing to replace it.\n' >&2; exit 69
    fi
    # Without --clear, venv repairs missing executables without deleting the directory.
    python3 -m venv "$root/web/.venv"
fi
"$python" -c 'import sys; assert (3, 12) <= sys.version_info[:2] < (3, 15), "Python 3.12–3.14 required"'
"$python" -m pip install --disable-pip-version-check -r "$root/web/requirements.lock"
"$python" -m pip check
bash "$root/backupctl.sh" doctor
command -v shellcheck >/dev/null || printf 'Optional: ShellCheck is not installed.\n'
printf 'Setup complete. Use bash start.sh --settings /absolute/path/settings.json.\n'
