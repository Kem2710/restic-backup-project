#!/usr/bin/env bash

calendar_valid() {
    if ! clean_text "$1" || (( ${#1} > 512 )); then invalid 'Calendar must be a single nonempty line, <=512 characters.'; return; fi
    command -v systemd-analyze >/dev/null || { error 'systemd-analyze is required to validate a calendar.'; return 69; }
    systemd-analyze calendar -- "$1" >/dev/null || { invalid 'Invalid OnCalendar expression; existing schedule preserved.'; return; }
}
# systemd specifiers (%) apply in both directives. ExecStart additionally
# expands $, whereas Environment values do not. Always emit quoted arguments.
unit_quote() {
    local s=$1 exec_mode=${2:-0}
    clean_text "$s" || return 65
    s=${s//\\/\\\\}; s=${s//\"/\\\"}; s=${s//%/%%}
    if (( exec_mode )); then s=${s//\$/\$\$}; fi
    printf '"%s"' "$s"
}
render_schedule() {
    local output=$1 calendar=$2 stage bash_bin
    calendar_valid "$calendar" || return
    require_restic || return
    password_check || return
    bash_bin=$(command -v bash)
    output=$(canonical "$output") || return
    mkdir -p -- "$output" || return 73
    [[ ! -L $output/backupctl.service && ! -L $output/backupctl.timer ]] || { invalid 'Unit files cannot be symlinks.'; return; }
    stage=$(mktemp -d "$output/.stage.XXXXXX") || return 73
    {
        cat "$APP_ROOT/systemd/backupctl.service.in"
        printf 'Environment=%s\n' "$(unit_quote "BACKUPCTL_RESTIC=$RESTIC_BIN")"
        printf 'Environment=%s\n' "$(unit_quote "XDG_STATE_HOME=${STATE_DIR%/backupctl}")"
        printf 'ExecStart=%s %s --config %s backup\n' "$(unit_quote "$bash_bin" 1)" "$(unit_quote "$APP_ROOT/backupctl.sh" 1)" "$(unit_quote "$CONFIG_FILE" 1)"
    } > "$stage/backupctl.service"
    {
        cat "$APP_ROOT/systemd/backupctl.timer.in"
        printf 'OnCalendar=%s\n\n[Install]\nWantedBy=timers.target\n' "$calendar"
    } > "$stage/backupctl.timer"
    # Verify offline in the system scope: these unit directives are valid in
    # both scopes. This works even when no user bus is accessible in a container.
    if ! systemd-analyze verify --man=no "$stage/backupctl.service" "$stage/backupctl.timer"; then
        rm -rf -- "$stage"; invalid 'Generated units failed verification; old units preserved.'; return
    fi
    chmod 600 "$stage/backupctl.service" "$stage/backupctl.timer"
    mv -f -- "$stage/backupctl.service" "$output/backupctl.service"
    mv -f -- "$stage/backupctl.timer" "$output/backupctl.timer"
    rmdir -- "$stage"
    printf 'Units written and verified: %s\nSchedule: %s (local system timezone)\n' "$output" "$calendar"
}
user_manager() {
    command -v systemctl >/dev/null || { error 'systemctl is missing.'; return 69; }
    systemctl --user "$@" || {
        local rc=$?
        error 'systemd user command failed. Use an Ubuntu login session with a user manager; see docs/SYSTEMD.md.'
        return "$rc"
    }
}

systemd_properties() {
    jq -Rn 'reduce inputs as $line ({}; if ($line|contains("=")) then
      ($line|index("=")) as $i | . + {($line[:$i]):$line[$i+1:]} else . end)'
}
systemd_unit_json() {
    local kind=$1 properties=$2
    jq --arg kind "$kind" '
      def timestamp: if .==null or .=="" or test("^(0+|n/a|\\(null\\))$") then null else . end;
      . as $p |
      {id:.Id,load_state:.LoadState,unit_file_state:(.UnitFileState // "unknown"),
       active_state:.ActiveState,sub_state:.SubState,result:(.Result // null),
       state:(if .LoadState=="not-found" then "not_installed"
         elif .LoadState!="loaded" then "load_error"
         elif .ActiveState=="failed" then "failed"
         elif $kind=="timer" then (if .ActiveState=="active" and .SubState=="waiting" then "waiting" else .ActiveState end)
         elif (.ActiveState=="activating" or .ActiveState=="active" or .ActiveState=="deactivating") then "running"
         elif ((.Result!=null and .Result!="" and .Result!="success") or ((.ExecMainStatus // "0")!="0")) then "failed"
         elif ((.ExecMainStartTimestamp|timestamp)!=null or (.ExecMainExitTimestamp|timestamp)!=null) then "succeeded"
         else "not_run_in_current_manager" end)} +
      (if $kind=="timer" then {calendar:(.TimersCalendar // null),next_trigger:(.NextElapseUSecRealtime|timestamp),last_trigger:(.LastTriggerUSec|timestamp)}
       else {exit_code:(try (.ExecMainStatus|tonumber) catch null),last_start:(.ExecMainStartTimestamp|timestamp),last_exit:(.ExecMainExitTimestamp|timestamp)} end)
    ' <<< "$properties"
}
scheduler_status_json() {
    local unit output rc timer='null' service='null' query_rc=0 properties data
    if ! command -v systemctl >/dev/null; then
        printf '{"manager":"not_available","timer":null,"service":null,"query_exit_code":69}\n'; return 69
    fi
    # status returns 3 for an ordinary inactive oneshot. Probe the bus separately
    # and use show properties, never translated human-readable status strings.
    if ! systemctl --user show-environment >/dev/null 2>&1; then
        error 'Cannot query systemd user manager. Repository status remains available.'
        printf '{"manager":"unreachable","timer":null,"service":null,"query_exit_code":70}\n'; return 70
    fi
    for unit in timer service; do
        rc=0
        output=$(systemctl --user show --no-pager --all \
            -p Id,LoadState,UnitFileState,ActiveState,SubState,Result,ExecMainStatus,ExecMainStartTimestamp,ExecMainExitTimestamp,NextElapseUSecRealtime,LastTriggerUSec,TimersCalendar \
            "backupctl.$unit") || rc=$?
        properties=$(systemd_properties <<< "$output")
        if ! jq -e '.Id!=null and .LoadState!=null and .ActiveState!=null' <<< "$properties" >/dev/null; then
            query_rc=70; data='{"state":"query_failed"}'
        elif (( rc != 0 )) && [[ $(jq -r '.LoadState' <<< "$properties") != not-found ]]; then
            query_rc=70; data='{"state":"query_failed"}'
        else data=$(systemd_unit_json "$unit" "$properties"); fi
        if [[ $unit == timer ]]; then timer=$data; else service=$data; fi
    done
    jq -cn --argjson timer "$timer" --argjson service "$service" --argjson rc "$query_rc" \
        '{manager:"reachable",scope:"user-global, configuration attribution unverified",timer:$timer,service:$service,query_exit_code:$rc}'
    return "$query_rc"
}
show_schedule_status() {
    local json=$1 data rc=0
    data=$(scheduler_status_json) || rc=$?
    if (( json )); then printf '%s\n' "$data"
    else jq -r '"User manager: \(.manager)\nTimer: \(.timer.state // "unknown"); enable/disable: \(.timer.unit_file_state // "unknown")\nLịch: \(.timer.calendar // "không có")\nLần tiếp theo: \(.timer.next_trigger // "chưa có")\nKích hoạt gần nhất: \(.timer.last_trigger // "chưa có")\nService: \(.service.state // "unknown"); Result=\(.service.result // "unknown"); exit=\(.service.exit_code // "unknown")\nBắt đầu gần nhất: \(.service.last_start // "chưa có"); kết thúc: \(.service.last_exit // "chưa có")"' <<< "$data"; fi
    return "$rc"
}
schedule_command() {
    case ${1:-status} in
        inspect|preview|web-install|web-update|web-enable|web-disable) web_schedule_command "$@"; return ;;
    esac
    local sub=${1:-status} calendar='*-*-* 02:00:00' output='' option_seen=0 json=0
    (( $# == 0 )) || shift
    while (( $# )); do
        case $1 in
            --calendar) need_value "$@" || return; calendar=$2; option_seen=1; shift 2 ;;
            --output) need_value "$@" || return; output=$2; shift 2 ;;
            --json) json=1; shift ;;
            *) usage_error "Unknown schedule argument: $1"; return ;;
        esac
    done
    local dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
    [[ $json == 0 || $sub == status ]] || { usage_error '--json is only valid for schedule status'; return; }
    case $sub in
        render)
            [[ -n $output ]] || { usage_error 'schedule render requires --output PATH'; return; }
            render_schedule "$output" "$calendar" ;;
        install|set-calendar)
            [[ -z $output ]] || { usage_error '--output is only valid with schedule render'; return; }
            if [[ $sub == set-calendar ]]; then
                (( option_seen )) || { usage_error 'set-calendar requires --calendar'; return; }
                [[ -f $dir/backupctl.timer && -f $dir/backupctl.service ]] || { invalid 'Run schedule install first.'; return; }
            fi
            render_schedule "$dir" "$calendar" || return
            user_manager daemon-reload || return
            if [[ $sub == set-calendar ]] && systemctl --user is-active --quiet backupctl.timer; then
                user_manager restart backupctl.timer || return
            fi
            printf 'Schedule installed. Enable explicitly with: schedule enable\n' ;;
        status|enable|disable)
            [[ -z $output && $option_seen == 0 ]] || { usage_error 'Calendar/output options are invalid for this schedule command'; return; }
            case $sub in
                status) show_schedule_status "$json" ;;
                enable) user_manager enable --now backupctl.timer ;;
                disable) user_manager disable --now backupctl.timer ;;
            esac ;;
        *) usage_error "Unknown schedule command: $sub" ;;
    esac
}
