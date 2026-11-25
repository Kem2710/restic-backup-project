#!/usr/bin/env bash

error() { printf 'backupctl: %s\n' "$*" >&2; }
invalid() { error "$*"; return 65; }
usage_error() { error "$* (see: backupctl.sh help)"; return 64; }
need_value() { [[ $# -ge 2 && -n $2 ]] || usage_error "Missing value for $1"; }

# Disallow control characters, including line breaks, in paths and unit values.
clean_text() { [[ -n $1 && ! $1 =~ [[:cntrl:]] ]]; }
canonical() {
    clean_text "$1" || { invalid 'Empty path or control character in path.'; return; }
    [[ $1 == /* ]] || { invalid "Use an absolute path: $1"; return; }
    realpath -m -- "$1"
}
within() { [[ $1 == "$2" || $2 == / || $1 == "$2/"* ]]; }
overlap() { within "$1" "$2" || within "$2" "$1"; }
nearest_dir() {
    local p=$1
    while [[ ! -e $p ]]; do p=$(dirname -- "$p"); done
    [[ -d $p && -w $p && -x $p ]] || { invalid "No writable directory ancestor: $1"; return; }
}
private_dir() {
    local p=$1
    [[ ! -L $p ]] || { invalid "Private directory must not be a symlink: $p"; return; }
    mkdir -p -- "$p" || return 73
    [[ -d $p && -O $p ]] || { invalid "Private directory not owned by this user: $p"; return; }
    chmod 700 -- "$p"
}

dependencies() {
    local cmd missing=0
    for cmd in jq flock realpath sha256sum stat mktemp date tail mv chmod mkdir find du cat dirname id rm rmdir sed head uname; do
        if ! command -v "$cmd" >/dev/null; then error "Missing dependency: $cmd. Run: bash scripts/install-deps.sh"; missing=1; fi
    done
    (( missing == 0 )) || return 69
}
require_restic() {
    RESTIC_BIN=$(command -v -- "${BACKUPCTL_RESTIC:-restic}") || {
        error 'Restic is missing. Run: bash scripts/install-deps.sh'; return 69;
    }
    local version
    version=$("$RESTIC_BIN" version) || return
    # 0.16 supports the common flags used here, including restore --verify.
    if [[ ! $version =~ restic\ ([0-9]+)\.([0-9]+)\.([0-9]+) ]]; then
        error 'Cannot parse Restic version.'; return 69
    fi
    if (( BASH_REMATCH[1] == 0 && BASH_REMATCH[2] < 16 )); then
        error 'Restic >= 0.16.0 is required.'; return 69
    fi
}

# Use a fixed, private per-UID directory, independent of configuration/XDG paths.
# Never unlink a lock file: another process could still hold its inode.
repo_lock() {
    local dir key
    dir="/tmp/backupctl-locks-$(id -u)"
    private_dir "$dir" || return
    key=$(printf '%s' "$REPOSITORY" | sha256sum)
    LOCK_PATH="$dir/${key%% *}.lock"
    [[ ! -L $LOCK_PATH && ( ! -e $LOCK_PATH || ( -f $LOCK_PATH && -O $LOCK_PATH ) ) ]] || {
        invalid 'Unsafe application lock file.'; return;
    }
    exec {REPO_LOCK_FD}>"$LOCK_PATH"
    flock -n "$REPO_LOCK_FD" || { error 'Another backupctl task holds this repository. Retry after it finishes.'; return 75; }
}

# Only fixed metadata is logged. No password, arbitrary command arguments or raw
# Restic stderr is written to the audit log. stdout stays machine readable.
log_event() {
    local phase=$1 rc=$2 result=$3 detail=${4:-} lock_fd timestamp
    private_dir "$STATE_DIR" || return
    [[ ! -L $STATE_DIR/events.jsonl && ! -L $STATE_DIR/log.lock ]] || return 73
    exec {lock_fd}>"$STATE_DIR/log.lock"
    flock "$lock_fd" || return
    # At most four generations, approximately 1 MiB each (one event may exceed
    # the threshold). Rotate while holding the same lock used for appending.
    if [[ -f $STATE_DIR/events.jsonl ]] && (( $(stat -c %s -- "$STATE_DIR/events.jsonl") >= 1048576 )); then
        local n
        for n in 2 1; do
            if [[ -f $STATE_DIR/events.jsonl.$n ]]; then mv -f -- "$STATE_DIR/events.jsonl.$n" "$STATE_DIR/events.jsonl.$((n+1))" || return 73; fi
        done
        mv -f -- "$STATE_DIR/events.jsonl" "$STATE_DIR/events.jsonl.1" || return 73
    fi
    timestamp=$(date --iso-8601=seconds)
    jq -cn --arg timestamp "$timestamp" --arg action "$ACTION" --arg phase "$phase" \
        --arg result "$result" --arg detail "$detail" --argjson exit_code "$rc" \
        --argjson duration "$((SECONDS - START_SECONDS))" --arg run_id "$AUDIT_RUN_ID" \
        --argjson scope "$AUDIT_SCOPE" --arg snapshot_id "${SNAPSHOT_RESULT_ID:-}" \
        --arg correlation_id "${BACKUPCTL_CORRELATION_ID:-}" \
        '{schema_version:2,timestamp:$timestamp,action:$action,phase:$phase,result:$result,exit_code:$exit_code,duration_seconds:$duration,detail:$detail,run_id:$run_id,scope:$scope,snapshot_id:(if $snapshot_id=="" then null else $snapshot_id end),correlation_id:(if $correlation_id=="" then null else $correlation_id end)}' >> "$STATE_DIR/events.jsonl" || return 73
    flock -u "$lock_fd"
    exec {lock_fd}>&-
}
finish() {
    local rc=$? result=success
    trap - EXIT
    (( rc == 0 )) || result=failed
    if [[ $ACTION == backup && $rc == 3 ]]; then result=incomplete; fi
    if [[ ${AUDIT_STARTED:-0} == 1 ]]; then
        if ! log_event end "$rc" "$result" "${RESULT_DETAIL:-}"; then
            error 'Unable to write final audit event.'
            (( rc != 0 )) || rc=73
        fi
    fi
    if [[ -n ${TASK_TMP:-} && -d $TASK_TMP ]]; then rm -rf -- "$TASK_TMP"; fi
    exit "$rc"
}
start_audit() {
    START_SECONDS=$SECONDS
    RESULT_DETAIL=''
    AUDIT_RUN_ID="$(date +%s%N)-$$-$RANDOM"
    AUDIT_SCOPE=$(current_scope)
    log_event start 0 running || { error 'Cannot write audit log; task was not started.'; return 73; }
    AUDIT_STARTED=1
    trap finish EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
}

# Explicit repository/password and a clean Restic environment prevent ambient
# RESTIC_PASSWORD(_COMMAND), repository files, or cache flags changing behavior.
restic_cmd() (
    local name bin=$RESTIC_BIN
    for name in ${!RESTIC_@}; do unset "$name"; done
    export RESTIC_CACHE_DIR="$STATE_DIR/cache"
    "$bin" --repo "$REPOSITORY" --password-file "$PASSWORD_FILE" "$@" </dev/null
)
mount_guard() {
    [[ -z $EXPECTED_MOUNT ]] && return 0
    command -v mountpoint >/dev/null || { error 'mountpoint is missing (util-linux).'; return 69; }
    mountpoint -q -- "$EXPECTED_MOUNT" || {
        error "Expected disk is not mounted at $EXPECTED_MOUNT. Mount it before retrying; no repository access attempted."; return 65;
    }
}
password_check() {
    [[ -f $PASSWORD_FILE && ! -L $PASSWORD_FILE && -O $PASSWORD_FILE && -r $PASSWORD_FILE && -s $PASSWORD_FILE ]] || {
        invalid 'Password file must be a nonempty, readable regular file owned by you. Use init interactively to create it.'; return;
    }
    local mode
    mode=$(stat -c %a -- "$PASSWORD_FILE")
    [[ $mode == 600 || $mode == 400 ]] || {
        invalid "Password file permissions must be 600 or 400. Run chmod 600 on: $PASSWORD_FILE"; return;
    }
    [[ $(stat -c %h -- "$PASSWORD_FILE") == 1 ]] || { invalid 'Password file must not have hard links.'; return; }
}
repository_ready() {
    mount_guard || return
    password_check || return
    [[ -f $REPOSITORY/config ]] || { error 'Repository is not initialized. Check mount/path, then run init explicitly.'; return 10; }
}
restic_hint() {
    case $1 in
        0) ;;
        3) error 'Operation incomplete; some files could not be read. Inspect stderr and permissions, then retry.' ;;
        10) error 'Repository missing. Check disk/path; run init explicitly only for a new repository.' ;;
        11) error 'Restic repository is locked. Wait for the other operation; locks are never removed automatically.' ;;
        12) error 'Wrong password. Check the configured password file; the repository was not reinitialized.' ;;
        *) error "Restic failed (exit $1). Inspect the error above, free space and permissions; rerun doctor/check as appropriate." ;;
    esac
}
run_restic() {
    local rc=0
    restic_cmd "$@" || rc=$?
    restic_hint "$rc"
    return "$rc"
}

# Khóa cấu hình dùng chung giữa CLI trực tiếp, API enqueue và worker.
config_lock() {
    local mode=${1:-shared} dir key
    dir="/tmp/backupctl-locks-$(id -u)"
    private_dir "$dir" || return
    key=$(printf '%s' "$CONFIG_FILE" | sha256sum)
    local path="$dir/config-${key%% *}.lock"
    [[ ! -L $path && ( ! -e $path || ( -f $path && -O $path ) ) ]] || return 65
    exec {CONFIG_LOCK_FD}>"$path"
    export BACKUPCTL_CONFIG_FD=$CONFIG_LOCK_FD
    if [[ $mode == exclusive ]]; then flock -xn "$CONFIG_LOCK_FD"
    else flock -sn "$CONFIG_LOCK_FD"; fi || { error 'Configuration is busy; nothing changed.'; return 75; }
}
config_read_release() {
    # Chỉ báo cáo status: đã nạp/kiểm tra toàn bộ config vào bộ nhớ, không ghi
    # config hay nguồn. Đóng fd trước truy vấn kho dài để không chặn policy.
    # Không LOCK_UN: không giải phóng khóa của một con đang dùng cùng fd.
    exec {CONFIG_LOCK_FD}>&-
    unset CONFIG_LOCK_FD BACKUPCTL_CONFIG_FD
}
schedule_lock() {
    local mode=${1:-exclusive} dir
    dir="/tmp/backupctl-locks-$(id -u)"
    private_dir "$dir" || return
    local path="$dir/schedule.lock"
    [[ ! -L $path && ( ! -e $path || ( -f $path && -O $path ) ) ]] || return 65
    exec {SCHEDULE_LOCK_FD}>"$path"
    if [[ $mode == shared ]]; then flock -sn "$SCHEDULE_LOCK_FD"
    else flock -xn "$SCHEDULE_LOCK_FD"; fi || { error 'Schedule is busy; nothing changed.'; return 75; }
}
