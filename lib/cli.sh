#!/usr/bin/env bash

help_text() {
    cat <<'EOF'
backupctl — automated local backup and safe recovery on Ubuntu
Usage: bash backupctl.sh [--config /absolute/config.json] COMMAND [OPTIONS]

  help, --help                      Show this help
  doctor                            Check tools and configuration, without changes
  configure --source PATH ... --repository PATH [options below]
  config show [--json] | validate    Inspect/validate configuration
  status [--json]                    Evidence-based backup age, sources and systemd
  init                              Explicit repository init; hidden password prompt
  backup [--json]                    Backup configured directories; never auto-init
  snapshots [--json]                 Snapshot IDs, times, hosts and source paths
  ls --snapshot ID|latest [--json]    List snapshot files (JSON Lines with --json)
  restore --snapshot ID|latest [--target PATH] [--path /snapshot/path] [--json]
  retention [--dry-run|--apply] [--json]  Preview by default; apply forget + prune
  check [--read-data] [--json]        Metadata check, or read all data explicitly
  stats [--mode restore-size|raw-data] [--json]  Logical/unique blob vs disk bytes
  schedule install [--calendar 'EXPR']   Write user units, do not enable
  schedule set-calendar --calendar 'EXPR'  Validate before changing the schedule
  schedule status|enable|disable        Control the systemd user timer
  schedule status [--json]              Query states; inactive is not a query error
  schedule render --output PATH [--calendar 'EXPR']  Verify units offline
  logs [--lines N] [--json]           Recent audit events (JSON Lines with --json)
  menu                              Interactive menu calling this same CLI

Configure options (absolute paths; quote spaces):
  --from FILE                       Import a complete JSON configuration
  --source PATH                     Repeat for multiple sources; replaces source list
  --repository PATH                 Local filesystem repository only
  --password-file PATH              Private file outside Git and source directories
  --exclude-file PATH|none           Restic exclude patterns, one per line
  --restore-dir PATH                Default parent for newly generated restore targets
  --mountpoint PATH|none             Refuse repository access if disk is not mounted
  --keep-last N --keep-daily N --keep-weekly N --keep-monthly N
  --max-backup-age-hours N           Positive integer, default 48 (legacy configs too)

Creation requires sources and repository; defaults: last=7 daily=7 weekly=4 monthly=6.
Updating configure preserves unspecified fields. At least one keep value must be >0.
No sudo is invoked by this CLI. See README.md and docs/QUICKSTART.vi.md.
EOF
}
doctor() {
    local missing=0 name
    printf 'Bash: %s\nOS: ' "$BASH_VERSION"
    if [[ -r /etc/os-release ]]; then sed -n 's/^PRETTY_NAME=//p' /etc/os-release; else uname -s; fi
    dependencies || missing=1
    if require_restic; then "$RESTIC_BIN" version; else missing=1; fi
    for name in jq flock; do
        if command -v "$name" >/dev/null; then "$name" --version | head -n 1; fi
    done
    for name in shellcheck systemctl systemd-analyze mountpoint; do
        if command -v "$name" >/dev/null; then
            if [[ $name == mountpoint ]]; then "$name" --version
            else "$name" --version | head -n 1; fi
        else printf 'Optional tool missing: %s\n' "$name"; fi
    done
    if command -v systemctl >/dev/null; then
        if systemctl --user show-environment >/dev/null 2>&1; then printf 'systemd user manager: reachable\n'
        else printf 'systemd user manager: unavailable; timer cannot be tested here\n'; fi
    fi
    if command -v jq >/dev/null && [[ -f $CONFIG_FILE ]]; then
        if load_config && validate_sources; then printf 'Configuration: valid\n'; else missing=1; fi
    else printf 'Configuration: not created (%s)\n' "$CONFIG_FILE"; fi
    (( missing == 0 )) || return 69
}
show_logs() {
    local lines=30 json=0
    while (( $# )); do
        case $1 in
            --lines) need_value "$@" || return; lines=$2; shift 2 ;;
            --json) json=1; shift ;;
            *) usage_error "Unknown logs option: $1"; return ;;
        esac
    done
    [[ $lines =~ ^[1-9][0-9]{0,4}$ ]] || { usage_error '--lines must be between 1 and 99999'; return; }
    if [[ ! -f $STATE_DIR/events.jsonl ]]; then
        (( json )) || printf 'No audit log yet.\n'
        return 0
    fi
    if (( json )); then tail -n "$lines" -- "$STATE_DIR/events.jsonl"
    else tail -n "$lines" -- "$STATE_DIR/events.jsonl" | jq -r '[.timestamp,.action,.phase,.result,("exit="+(.exit_code|tostring)),("seconds="+(.duration_seconds|tostring)),.detail]|join(" | ")'; fi
}
menu() {
    [[ -t 0 ]] || { usage_error 'menu requires an interactive terminal'; return; }
    local choice snapshot target selected
    local cli=(bash "$APP_ROOT/backupctl.sh" --config "$CONFIG_FILE")
    while true; do
        printf '\n1 Doctor  2 Configure  3 Init  4 Backup  5 Snapshots\n6 Files  7 Restore  8 Retention preview  9 Check  10 Stats\n11 Timer status  12 Logs  13 Status  14 Backup age threshold  0 Exit\n'
        IFS= read -r -p 'Choice: ' choice || return 0
        case $choice in
            0) return 0 ;;
            1) "${cli[@]}" doctor || true ;;
            2)
                local src repo pass restore
                IFS= read -r -p 'Source directory (add more later with configure --source): ' src || return
                IFS= read -r -p 'Repository directory: ' repo || return
                IFS= read -r -p 'Password file (outside Git/sources): ' pass || return
                IFS= read -r -p 'Default restore parent: ' restore || return
                "${cli[@]}" configure --source "$src" --repository "$repo" --password-file "$pass" --restore-dir "$restore" || true ;;
            3) "${cli[@]}" init || true ;;
            4) "${cli[@]}" backup || true ;;
            5) "${cli[@]}" snapshots || true ;;
            6) IFS= read -r -p 'Snapshot ID or latest: ' snapshot || return
               "${cli[@]}" ls --snapshot "$snapshot" || true ;;
            7) IFS= read -r -p 'Snapshot ID or latest: ' snapshot || return
               IFS= read -r -p 'Target (empty = generated default): ' target || return
               IFS= read -r -p 'Snapshot path (empty = all): ' selected || return
               local restore_args=(restore --snapshot "$snapshot")
               [[ -z $target ]] || restore_args+=(--target "$target")
               [[ -z $selected ]] || restore_args+=(--path "$selected")
               "${cli[@]}" "${restore_args[@]}" || true ;;
            8) "${cli[@]}" retention --dry-run || true ;;
            9) "${cli[@]}" check || true ;;
            10) "${cli[@]}" stats || true ;;
            11) "${cli[@]}" schedule status || true ;;
            12) "${cli[@]}" logs || true ;;
            13) "${cli[@]}" status || true ;;
            14) local age
                IFS= read -r -p 'Maximum backup age in hours (positive integer): ' age || return
                "${cli[@]}" configure --max-backup-age-hours "$age" || true ;;
            *) error 'Unknown choice.' ;;
        esac
    done
}
dispatch() {
    local cmd=$1 json=0 snapshot='' target='' selected='' deep=0 mode=restore-size apply=0 dry=0
    shift
    case $cmd in
        configure) configure "$@"; return ;;
        policy) policy_command "$@"; return ;;
        doctor) (( $# == 0 )) || { usage_error 'doctor takes no arguments'; return; }; doctor; return ;;
        logs) show_logs "$@"; return ;;
        menu) (( $# == 0 )) || { usage_error 'menu takes no arguments'; return; }; menu; return ;;
        config)
            local sub=${1:-show}; (( $# == 0 )) || shift
            case $sub in
                show) [[ $# == 0 || ( $# == 1 && $1 == --json ) ]] || { usage_error 'config show accepts only --json'; return; }
                    load_config || return; jq . <<< "$CONFIG_JSON" ;;
                validate) (( $# == 0 )) || { usage_error 'config validate takes no arguments'; return; }
                    load_config && validate_sources && printf 'Configuration is valid.\n' ;;
                *) usage_error 'Use config show or config validate' ;;
            esac
            return ;;
        schedule) schedule_command "$@"; return ;;
        status)
            [[ $# == 0 || ( $# == 1 && $1 == --json ) ]] || { usage_error 'status accepts only --json'; return; }
            (( $# == 0 )) || json=1
            load_config || return
            config_read_release
            aggregate_status "$json"; return ;;
        init|backup|snapshots|ls|restore|retention|check|stats) ;;
        *) usage_error "Unknown command: $cmd"; return ;;
    esac
    while (( $# )); do
        case $1 in
            --json) [[ $cmd != init ]] || { usage_error 'init does not support --json'; return; }; json=1; shift ;;
            --snapshot) [[ $cmd == ls || $cmd == restore ]] || { usage_error '--snapshot is only for ls/restore'; return; }
                need_value "$@" || return; snapshot=$2; shift 2 ;;
            --target|--path) [[ $cmd == restore ]] || { usage_error "$1 is only for restore"; return; }
                need_value "$@" || return
                if [[ $1 == --target ]]; then target=$2; else selected=$2; fi; shift 2 ;;
            --apply|--dry-run) [[ $cmd == retention ]] || { usage_error "$1 is only for retention"; return; }
                if [[ $1 == --apply ]]; then apply=1; else dry=1; fi; shift ;;
            --read-data) [[ $cmd == check ]] || { usage_error '--read-data is only for check'; return; }; deep=1; shift ;;
            --mode) [[ $cmd == stats ]] || { usage_error '--mode is only for stats'; return; }
                need_value "$@" || return; mode=$2; shift 2 ;;
            *) usage_error "Unknown argument for $cmd: $1"; return ;;
        esac
    done
    if [[ $cmd == ls || $cmd == restore ]]; then
        [[ -n $snapshot ]] || { usage_error '--snapshot is required'; return; }
        validate_snapshot_arg "$snapshot" || return
    fi
    (( apply == 0 || dry == 0 )) || { usage_error 'Choose either --apply or --dry-run'; return; }
    [[ $mode == restore-size || $mode == raw-data ]] || { usage_error 'stats mode must be restore-size or raw-data'; return; }
    require_restic || return
    repo_lock || return
    local args=()
    (( json == 0 )) || args+=(--json)
    case $cmd in
        init) init_repository ;;
        backup) backup_sources "$json" ;;
        snapshots) repository_ready && run_restic snapshots "${args[@]}" ;;
        ls) repository_ready && resolve_snapshot "$snapshot" && run_restic ls "${args[@]}" "$SNAPSHOT_ID" ;;
        restore) restore_snapshot "$snapshot" "$target" "$selected" "$json" ;;
        retention)
            if [[ ${BACKUPCTL_JOB_OPERATION:-} == retention_preview ]]; then
                (( apply == 0 )) || return 64
                management_retention
            else retention_policy "$apply" "$json"; fi ;;
        check) repository_ready || return
            (( deep == 0 )) || args+=(--read-data)
            if [[ ${BACKUPCTL_JOB_OPERATION:-} == check || ${BACKUPCTL_JOB_OPERATION:-} == check_read_data ]]; then
                management_check "$deep"
            else run_restic check "${args[@]}"; fi ;;
        stats) repository_stats "$json" "$mode" ;;
    esac
}
main() {
    (( BASH_VERSINFO[0] >= 4 )) || { error 'Bash >=4 is required.'; return 69; }
    CONFIG_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/backupctl/config.json"
    if [[ ${1:-} == --config ]]; then need_value "$@" || return; CONFIG_FILE=$2; shift 2; fi
    local cmd=${1:-help} arg
    (( $# == 0 )) || shift
    # Help must work even before dependencies/configuration exist.
    for arg in "$cmd" "$@"; do if [[ $arg == --help || $arg == -h ]]; then help_text; return 0; fi; done
    if [[ $cmd == help ]]; then help_text; return 0; fi
    CONFIG_FILE=$(canonical "$CONFIG_FILE") || return
    STATE_DIR=$(canonical "${XDG_STATE_HOME:-$HOME/.local/state}/backupctl") || return
    if [[ $cmd == doctor ]]; then dispatch doctor "$@"; return; fi
    dependencies || return
    # shellcheck disable=SC2034 # Used by audit functions in common.sh.
    ACTION=$cmd
    case $cmd in
        configure) config_lock exclusive || return ;;
        policy) if [[ ${1:-show} == update ]]; then config_lock exclusive || return
                else config_lock shared || return; fi ;;
        help|logs|menu) ;;
        *) config_lock shared || return ;;
    esac
    if [[ $cmd == schedule ]]; then
        case ${1:-status} in
            status|inspect|preview|render) schedule_lock shared || return ;;
            *) schedule_lock exclusive || return ;;
        esac
    fi
    if [[ -n ${BACKUPCTL_JOB_OPERATION:-} ]]; then
        [[ ${BACKUPCTL_REQUEST_DIGEST:-} =~ ^[a-f0-9]{64}$ ]] || return 65
        case "$BACKUPCTL_JOB_OPERATION:$cmd" in
            policy_update:policy|schedule_install:schedule|schedule_update:schedule|schedule_enable:schedule|schedule_disable:schedule|check:check|check_read_data:check|retention_preview:retention)
                # shellcheck disable=SC2034 # log_event sử dụng action đã chọn.
                ACTION=$BACKUPCTL_JOB_OPERATION ;;
            *) return 64 ;;
        esac
    fi
    # Validate configured paths before writing logs/cache so a misplaced state
    # directory cannot modify a repository, source, password or config file.
    # configure starts its own audit only after validating the candidate config.
    case $cmd in
        init|backup|restore|retention|check|stats)
            if [[ $cmd == backup || $cmd == restore || -n ${BACKUPCTL_JOB_OPERATION:-} ]]; then verify_job_context || return; fi
            load_config || return
            if [[ $cmd == backup || $cmd == restore || -n ${BACKUPCTL_JOB_OPERATION:-} ]]; then verify_job_context loaded || return; fi
            start_audit || return ;;
        policy)
            verify_job_context || return
            load_config || return
            verify_job_context loaded || return ;;
        snapshots|ls)
            # Read-only web endpoints must not append audit entries on refresh.
            # Restic's normal read/cache/lock behavior remains enabled.
            load_config || return
            if [[ $cmd == ls ]]; then
                private_dir "$STATE_DIR" || return
                trap finish_read_query EXIT
            fi ;;
        schedule)
            # Querying timer state does not require a valid backup configuration
            # and must not append to the real user's audit log.
            case ${1:-status} in
                status) ;;
                inspect|preview) load_config || return ;;
                *) verify_job_context || return; load_config || return
                   verify_job_context loaded || return; start_audit || return ;;
            esac ;;
    esac
    dispatch "$cmd" "$@"
}

# Optional worker context. Legacy CLI invocations do not need these variables.
verify_job_context() {
    local expected=${BACKUPCTL_EXPECTED_CONFIG_SHA256:-} correlation=${BACKUPCTL_CORRELATION_ID:-} actual
    if [[ -n $correlation ]]; then
        [[ $correlation =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || {
            invalid 'Invalid backup correlation ID.'; return;
        }
    fi
    if [[ -n $expected ]]; then
        [[ $expected =~ ^[0-9a-f]{64}$ ]] || { invalid 'Invalid configuration fingerprint.'; return; }
        actual=$(sha256sum -- "$CONFIG_FILE") || return 65
        [[ ${actual%% *} == "$expected" ]] || { invalid 'Backup configuration changed.'; return; }
    fi
    if [[ ${1:-} == loaded && -n ${BACKUPCTL_EXPECTED_SCOPE_SHA256:-} ]]; then
        [[ $BACKUPCTL_EXPECTED_SCOPE_SHA256 =~ ^[0-9a-f]{64}$ ]] || { invalid 'Invalid scope fingerprint.'; return; }
        actual=$(current_scope | jq -cS '{config_file,repository,sources}' | sha256sum) || return 65
        [[ ${actual%% *} == "$BACKUPCTL_EXPECTED_SCOPE_SHA256" ]] || {
            invalid 'Backup scope changed.'; return;
        }
    fi

}

# Chỉ dọn thư mục tác vụ do resolve_snapshot/mktemp của truy vấn tạo ra.
finish_read_query() {
    local rc=$?
    trap - EXIT
    if [[ -n ${TASK_TMP:-} && -d $TASK_TMP ]]; then rm -rf -- "$TASK_TMP"; fi
    exit "$rc"
}
