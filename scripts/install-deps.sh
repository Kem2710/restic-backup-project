#!/usr/bin/env bash
set -Eeuo pipefail
# This script is the only place sudo is invoked, and only when the user runs it.
if (( $# )); then printf 'Usage: bash scripts/install-deps.sh\n' >&2; exit 64; fi
if ! command -v apt-get >/dev/null; then printf 'Ubuntu/Debian apt-get is required.\n' >&2; exit 69; fi
packages=(bash restic jq util-linux coreutils findutils sed grep systemd shellcheck)
if (( EUID == 0 )); then
    apt-get update
    apt-get install -y "${packages[@]}"
else
    command -v sudo >/dev/null || { printf 'sudo missing; ask your administrator to install the listed dependencies.\n' >&2; exit 69; }
    sudo apt-get update
    sudo apt-get install -y "${packages[@]}"
fi
