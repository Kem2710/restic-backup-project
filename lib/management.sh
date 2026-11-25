#!/usr/bin/env bash

policy_json() {
    jq -c '{max_backup_age_hours,keep_last:.retention.keep_last,keep_daily:.retention.keep_daily,
            keep_weekly:.retention.keep_weekly,keep_monthly:.retention.keep_monthly}' <<< "$CONFIG_JSON"
}
policy_show() {
    jq -c --argjson policy "$(policy_json)" --arg config "$CONFIG_FILE" \
        '{config_file:$config,repository,sources,policy:$policy}' <<< "$CONFIG_JSON"
}
management_emit() {
    local rc=$1 data=$2
    # shellcheck disable=SC2034 # finish sử dụng; dữ liệu đã chọn khóa rõ ràng.
    RESULT_DETAIL=$(jq -cn --arg operation "$BACKUPCTL_JOB_OPERATION" \
        --arg request_digest "$BACKUPCTL_REQUEST_DIGEST" --argjson rc "$rc" --argjson data "$data" \
        '{operation:$operation,request_digest:$request_digest,completed:($rc==0),cli_exit_code:$rc} + $data')
    jq -c '.+{message_type:"management_result"}' <<< "$RESULT_DETAIL"
}
policy_command() {
    local sub=${1:-show} before after arg
    (( $# == 0 )) || shift
    if [[ $sub == show ]]; then
        [[ $# == 0 || ( $# == 1 && $1 == --json ) ]] || return 64
        policy_show; return
    fi
    [[ $sub == update && ${BACKUPCTL_JOB_OPERATION:-} == policy_update ]] || return 64
    local args=()
    while (( $# )); do
        arg=$1
        case $arg in
            --max-backup-age-hours|--keep-last|--keep-daily|--keep-weekly|--keep-monthly)
                need_value "$@" || return; args+=("$arg" "$2"); shift 2 ;;
            *) return 64 ;;
        esac
    done
    before=$(policy_json)
    configure "${args[@]}" >/dev/null || return
    load_config || return
    after=$(policy_json)
    management_emit 0 "$(jq -cn --argjson before "$before" --argjson after "$after" '{before:$before,after:$after}')"
}
management_check() {
    local deep=$1 rc=0
    TASK_TMP=$(mktemp -d "$STATE_DIR/task.XXXXXX") || return 73
    local args=(check --json)
    (( deep == 0 )) || args+=(--read-data)
    run_restic "${args[@]}" > "$TASK_TMP/check.jsonl" || rc=$?
    cat -- "$TASK_TMP/check.jsonl"
    management_emit "$rc" "$(jq -cn --arg mode "$(if (( deep )); then printf read_data; else printf metadata; fi)" '{mode:$mode}')"
    return "$rc"
}
management_retention() {
    local rc=0 key digest groups keep remove
    TASK_TMP=$(mktemp -d "$STATE_DIR/task.XXXXXX") || return 73
    local args=(forget --dry-run --json --group-by 'host,paths')
    for key in last daily weekly monthly; do
        args+=("--keep-$key" "$(jq -r --arg key "keep_$key" '.retention[$key]' <<< "$CONFIG_JSON")")
    done
    run_restic "${args[@]}" > "$TASK_TMP/plan.json" || rc=$?
    if (( rc != 0 )); then management_emit "$rc" '{}'; return "$rc"; fi
    jq -e 'type=="array"' "$TASK_TMP/plan.json" >/dev/null || return 65
    jq -c 'to_entries[] | .key as $group | .value as $v |
      ([($v.keep // [])[] | {decision:"keep",id:.id,time:.time}] +
       [($v.remove // [])[] | {decision:"remove",id:.id,time:.time}])[] |
      . + {message_type:"retention_item",group:$group,hostname:$v.host,paths:$v.paths}' \
      "$TASK_TMP/plan.json" > "$TASK_TMP/items.jsonl" || return
    digest=$(sha256sum -- "$TASK_TMP/items.jsonl"); digest=${digest%% *}
    groups=$(jq 'length' "$TASK_TMP/plan.json")
    keep=$(jq '[.[]|(.keep // [])|length]|add // 0' "$TASK_TMP/plan.json")
    remove=$(jq '[.[]|(.remove // [])|length]|add // 0' "$TASK_TMP/plan.json")
    cat -- "$TASK_TMP/items.jsonl"
    management_emit 0 "$(jq -cn --arg digest "$digest" --argjson groups "$groups" --argjson keep "$keep" \
        --argjson remove "$remove" --argjson policy "$(policy_json)" \
        '{preview_only:true,group_by:"host,paths",groups:$groups,keep:$keep,remove:$remove,result_sha256:$digest,policy:$policy}')"
}
