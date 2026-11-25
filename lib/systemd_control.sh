#!/usr/bin/env bash
# Điều khiển web chỉ hỗ trợ unit do chính bộ sinh này tạo và đã chứng thực.
managed_arguments() {
    local restic=${BACKUPCTL_REAL_RESTIC:-$RESTIC_BIN}
    MANAGED_ARGS=(/usr/bin/env -i 'PATH=/usr/local/bin:/usr/bin:/bin' "HOME=$HOME" 'LANG=C.UTF-8' 'LC_ALL=C.UTF-8'
        "XDG_CONFIG_HOME=${XDG_CONFIG_HOME:-$HOME/.config}" "XDG_STATE_HOME=${STATE_DIR%/backupctl}"
        "XDG_CACHE_HOME=${XDG_CACHE_HOME:-$HOME/.cache}" "BACKUPCTL_RESTIC=$restic"
        "$BASH" --noprofile --norc "${BACKUPCTL_MANAGED_CLI_PATH:-$APP_ROOT/backupctl.sh}" --config "$CONFIG_FILE" backup)
}
managed_service() {
    local value
    cat "$APP_ROOT/systemd/backupctl.service.in"
    printf '# backupctl-web-managed-v5\nExecStart='
    for value in "${MANAGED_ARGS[@]}"; do unit_quote "$value" 1; printf ' '; done
    printf '\n'
}
managed_timer() {
    cat "$APP_ROOT/systemd/backupctl.timer.in"
    printf '# backupctl-web-managed-v5\nOnCalendar=%s\n\n[Install]\nWantedBy=timers.target\n' "$1"
}
unit_properties() {
    systemctl --user show --no-pager --all \
      -p Id,LoadState,FragmentPath,DropInPaths,Unit,Triggers,UnitFileState,ActiveState,SubState,TimersCalendar,ExecStart,ExecStartPre,ExecStartPost,ExecStop,ExecStopPost,ExecCondition,EnvironmentFiles \
      "$1" | systemd_properties
}
bus_property() {
    busctl --user --json=short get-property org.freedesktop.systemd1 \
      "/org/freedesktop/systemd1/unit/backupctl_2e$1" "org.freedesktop.systemd1.$2" "$3"
}
web_scope_json() {
    local dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user" service timer exec_data env_data files_data delay accuracy persistent
    local state=unverified reason=definition_mismatch calendar='' s_hash=missing t_hash=missing expected_s expected_t version paths root kind
    local drop=0 effective=0
    if ! command -v busctl >/dev/null || ! systemctl --user show-environment >/dev/null 2>&1; then
        printf '{"state":"unreachable","reason":"user_bus_unavailable","unit_fingerprint":null}\n'; return
    fi
    service=$(unit_properties backupctl.service) || service='{}'
    timer=$(unit_properties backupctl.timer) || timer='{}'
    [[ ! -f $dir/backupctl.service ]] || { s_hash=$(sha256sum -- "$dir/backupctl.service"); s_hash=${s_hash%% *}; }
    [[ ! -f $dir/backupctl.timer ]] || { t_hash=$(sha256sum -- "$dir/backupctl.timer"); t_hash=${t_hash%% *}; }
    [[ $(jq -r '.DropInPaths // ""' <<< "$service") == '' && $(jq -r '.DropInPaths // ""' <<< "$timer") == '' ]] || drop=1
    paths=$(systemd-analyze --user unit-paths 2>/dev/null) || paths=''
    [[ -n $paths ]] || drop=1
    while IFS= read -r root; do
        [[ $root == /* ]] || continue
        for kind in backupctl.service backupctl.timer service timer; do
            if [[ -d $root/$kind.d ]] && find "$root/$kind.d" -maxdepth 1 -name '*.conf' -print -quit | read -r _; then drop=1; fi
        done
    done <<< "$paths"
    if [[ $(jq -r '.LoadState' <<< "$service") == not-found && $(jq -r '.LoadState' <<< "$timer") == not-found &&
          ! -e $dir/backupctl.service && ! -L $dir/backupctl.service && ! -e $dir/backupctl.timer && ! -L $dir/backupctl.timer && $drop == 0 ]]; then
        state=absent; reason=not_installed
    elif [[ ! -L $dir && ! -L $dir/backupctl.service && ! -L $dir/backupctl.timer &&
            $(canonical "$dir") == "$dir" && -f $dir/backupctl.service && -f $dir/backupctl.timer ]]; then
        calendar=$(sed -n 's/^OnCalendar=//p' "$dir/backupctl.timer")
        if [[ $calendar =~ ^\*-\*-\*\ ([0-1][0-9]|2[0-3]):[0-5][0-9]:00$ ]]; then
            expected_s=$(managed_service | sha256sum); expected_s=${expected_s%% *}
            expected_t=$(managed_timer "$calendar" | sha256sum); expected_t=${expected_t%% *}
            exec_data=$(bus_property service Service ExecStart 2>/dev/null) || exec_data='{}'
            env_data=$(bus_property service Service Environment 2>/dev/null) || env_data='{}'
            files_data=$(bus_property service Service EnvironmentFiles 2>/dev/null) || files_data='{}'
            delay=$(bus_property timer Timer RandomizedDelayUSec 2>/dev/null) || delay='{}'
            accuracy=$(bus_property timer Timer AccuracyUSec 2>/dev/null) || accuracy='{}'
            persistent=$(bus_property timer Timer Persistent 2>/dev/null) || persistent='{}'
            local args_json
            args_json=$(printf '%s\0' "${MANAGED_ARGS[@]}" | jq -Rs 'split("\u0000")[:-1]')
            if jq -e --argjson args "$args_json" '.type=="a(sasbttttuii)" and (.data|length)==1 and .data[0][0]=="/usr/bin/env" and .data[0][1]==$args and .data[0][2]==false' <<< "$exec_data" >/dev/null &&
               jq -e '.data==["PATH=/usr/local/bin:/usr/bin:/bin"]' <<< "$env_data" >/dev/null &&
               jq -e '.data==[]' <<< "$files_data" >/dev/null &&
               jq -e '.data==300000000' <<< "$delay" >/dev/null && jq -e '.data==60000000' <<< "$accuracy" >/dev/null &&
               jq -e '.data==true' <<< "$persistent" >/dev/null; then effective=1; fi
            if [[ $s_hash == "$expected_s" && $t_hash == "$expected_t" && $effective == 1 && $drop == 0 ]] &&
               jq -e --arg path "$dir/backupctl.service" '.Id=="backupctl.service" and .LoadState=="loaded" and .FragmentPath==$path and ([.ExecStartPre,.ExecStartPost,.ExecStop,.ExecStopPost,.ExecCondition]|all(.==null or .==""))' <<< "$service" >/dev/null &&
               jq -e --arg path "$dir/backupctl.timer" --arg calendar "$calendar" '.Id=="backupctl.timer" and .LoadState=="loaded" and .FragmentPath==$path and .Unit=="backupctl.service" and .Triggers=="backupctl.service" and (.TimersCalendar|contains("OnCalendar="+$calendar+" ;")) and (.UnitFileState=="enabled" or .UnitFileState=="disabled") and (.ActiveState=="active" or .ActiveState=="inactive")' <<< "$timer" >/dev/null; then
                state=matched; reason=verified
            else reason=effective_or_definition_mismatch; fi
        fi
    fi
    (( drop == 0 )) || { state=unverified; reason=override_detected; }
    version=$(jq -cn --arg s "$s_hash" --arg t "$t_hash" --arg state "$state" --arg reason "$reason" \
        --argjson service "$service" --argjson timer "$timer" \
        '{s:$s,t:$t,state:$state,reason:$reason,service:($service|{Id,LoadState,FragmentPath,DropInPaths}),timer:($timer|{Id,LoadState,FragmentPath,DropInPaths,Unit,UnitFileState,ActiveState})}' | sha256sum)
    jq -cn --arg state "$state" --arg reason "$reason" --arg version "${version%% *}" --arg calendar "$calendar" \
      --arg timezone "$(date +'%Z (%z)')" --arg config "$CONFIG_FILE" --arg cli "${BACKUPCTL_MANAGED_CLI_PATH:-$APP_ROOT/backupctl.sh}" --arg home "$HOME" --arg state_dir "$STATE_DIR" \
      --argjson timer "$timer" '{state:$state,reason:$reason,unit_fingerprint:$version,calendar:(if $calendar=="" then null else $calendar end),timezone:$timezone,
        expected:{cli:$cli,config_file:$config,home:$home,state:$state_dir},timer_enabled:($timer.UnitFileState=="enabled"),timer_active:($timer.ActiveState=="active"),persistent:(if $state=="matched" then true else null end),randomized_delay_seconds:(if $state=="matched" then 300 else null end),accuracy_seconds:(if $state=="matched" then 60 else null end)}'
}
web_schedule_preview() {
    local calendar=$1 inspection next
    calendar_valid "$calendar" || return
    inspection=$(web_scope_json)
    next=$(systemd-analyze calendar -- "$calendar" | sed -n 's/^[[:space:]]*Next elapse: //p')
    jq -cn --argjson scope "$inspection" --arg calendar "$calendar" --arg next "$next" --arg timezone "$(date +'%Z (%z)')" \
      '{scope:$scope,calendar:$calendar,next_expected:$next,timezone:$timezone,persistent:true,randomized_delay_seconds:300,accuracy_seconds:60}'
}
web_schedule_apply() {
    local action=$1 calendar=$2 before after dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user" old_enabled old_active rc=0 rollback=complete recovery stage
    before=$(web_scope_json)
    [[ $(jq -r '.unit_fingerprint // ""' <<< "$before") == "${BACKUPCTL_EXPECTED_UNIT_FINGERPRINT:-}" ]] || { error 'Unit fingerprint changed.'; return 76; }
    if [[ $action == web-install ]]; then
        [[ $(jq -r '.state' <<< "$before") == absent ]] || { error 'Refusing to overwrite unverified or existing units.'; return 77; }
    else [[ $(jq -r '.state' <<< "$before") == matched ]] || { error 'Unit scope not verified.'; return 77; }; fi
    old_enabled=$(jq -r '.timer_enabled' <<< "$before"); old_active=$(jq -r '.timer_active' <<< "$before")
    recovery="$STATE_DIR/unit-recovery-$BACKUPCTL_CORRELATION_ID"
    private_dir "$recovery" || return
    if [[ $action == web-install || $action == web-update ]]; then
        calendar_valid "$calendar" || return
        mkdir -p -- "$dir" || return 73
        [[ ! -L $dir && $(canonical "$dir") == "$dir" ]] || return 65
        stage=$(mktemp -d "$dir/.web-stage.XXXXXX") || return 73
        managed_service > "$stage/backupctl.service"
        managed_timer "$calendar" > "$stage/backupctl.timer"
        if ! systemd-analyze verify --man=no "$stage/backupctl.service" "$stage/backupctl.timer"; then
            rm -rf -- "$stage"; return 65
        fi
        local kind
        for kind in service timer; do
            if [[ -f $dir/backupctl.$kind ]]; then cp -- "$dir/backupctl.$kind" "$recovery/backupctl.$kind" || return 73; fi
        done
        chmod 600 "$stage/backupctl.service" "$stage/backupctl.timer"
        mv -f -- "$stage/backupctl.service" "$dir/backupctl.service" || rc=73
        if (( rc == 0 )); then mv -f -- "$stage/backupctl.timer" "$dir/backupctl.timer" || rc=73; fi
        rm -rf -- "$stage"
        if (( rc == 0 )); then user_manager daemon-reload || rc=$?; fi
        if (( rc == 0 )) && [[ $old_active == true ]]; then user_manager restart backupctl.timer || rc=$?; fi
    elif [[ $action == web-enable ]]; then user_manager enable --now backupctl.timer || rc=$?
    else user_manager disable --now backupctl.timer || rc=$?; fi
    after=$(web_scope_json)
    if (( rc == 0 )); then
        [[ $(jq -r '.state' <<< "$after") == matched ]] || rc=70
        if [[ $action == web-enable ]]; then jq -e '.timer_enabled and .timer_active' <<< "$after" >/dev/null || rc=70; fi
        if [[ $action == web-disable ]]; then jq -e '(.timer_enabled|not) and (.timer_active|not)' <<< "$after" >/dev/null || rc=70; fi
        if [[ $action == web-install || $action == web-update ]]; then [[ $(jq -r '.calendar' <<< "$after") == "$calendar" ]] || rc=70; fi
    fi
    if (( rc != 0 )); then
        if [[ $action == web-install || $action == web-update ]]; then
            for kind in service timer; do
                if [[ -f $recovery/backupctl.$kind ]]; then cp -- "$recovery/backupctl.$kind" "$dir/backupctl.$kind" || rollback=unverified
                elif [[ $action == web-install ]]; then rm -f -- "$dir/backupctl.$kind" || rollback=unverified; fi
            done
            user_manager daemon-reload || rollback=unverified
        fi
        if [[ $(jq -r '.state' <<< "$before") == matched ]]; then
            if [[ $old_enabled == true ]]; then user_manager enable backupctl.timer || rollback=unverified
            else user_manager disable backupctl.timer || rollback=unverified; fi
            if [[ $old_active == true ]]; then user_manager start backupctl.timer || rollback=unverified
            else user_manager stop backupctl.timer || rollback=unverified; fi
        fi
        after=$(web_scope_json)
        [[ $(jq -r '.state' <<< "$before") == "$(jq -r '.state' <<< "$after")" &&
           $(jq -r '.calendar' <<< "$before") == "$(jq -r '.calendar' <<< "$after")" &&
           $(jq -r '.timer_enabled' <<< "$before") == "$(jq -r '.timer_enabled' <<< "$after")" &&
           $(jq -r '.timer_active' <<< "$before") == "$(jq -r '.timer_active' <<< "$after")" ]] || rollback=unverified
    fi
    local result
    result=$(jq -cn --argjson before "$before" --argjson after "$after" --arg rollback "$rollback" --arg recovery "$recovery" \
      '{before:($before|{calendar,timer_enabled,timer_active}),after:($after|{calendar,timer_enabled,timer_active}),rollback:$rollback,uncertain:($rollback=="unverified"),recovery_path:$recovery}')
    management_emit "$rc" "$result"
    return "$rc"
}
web_schedule_command() {
    local action=$1 calendar=''
    shift
    while (( $# )); do
        case $1 in
            --json) shift ;;
            --calendar) need_value "$@" || return; calendar=$2; shift 2 ;;
            *) return 64 ;;
        esac
    done
    require_restic || return
    managed_arguments
    case $action in
        inspect) web_scope_json ;;
        preview) web_schedule_preview "$calendar" ;;
        *) [[ -n ${BACKUPCTL_JOB_OPERATION:-} ]] || return 64
            web_schedule_apply "$action" "$calendar" ;;
    esac
}
