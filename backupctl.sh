#!/usr/bin/env bash
# Bash orchestrates the application; Restic remains an independently installed CLI.
set -Eeuo pipefail
umask 077
APP_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib/common.sh
source "$APP_ROOT/lib/common.sh"
# shellcheck source=lib/config.sh
source "$APP_ROOT/lib/config.sh"
# shellcheck source=lib/operations.sh
source "$APP_ROOT/lib/operations.sh"
# shellcheck source=lib/schedule.sh
source "$APP_ROOT/lib/schedule.sh"
# shellcheck source=lib/management.sh
source "$APP_ROOT/lib/management.sh"
# shellcheck source=lib/systemd_control.sh
source "$APP_ROOT/lib/systemd_control.sh"
# shellcheck source=lib/status.sh
source "$APP_ROOT/lib/status.sh"
# shellcheck source=lib/cli.sh
source "$APP_ROOT/lib/cli.sh"
main "$@"
