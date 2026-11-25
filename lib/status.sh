#!/usr/bin/env bash

# The identity intentionally excludes retention/password settings: changing
# those does not change which host/source set a backup represents.
current_scope() {
    jq -cn --arg config "$CONFIG_FILE" --arg repository "$REPOSITORY" \
        --arg hostname "$(uname -n)" --argjson sources "$(jq -c '.sources | sort | unique' <<< "$CONFIG_JSON")" \
        '{config_file:$config,repository:$repository,hostname:$hostname,sources:$sources}'
}

status_audit() {
    local scope=$1 file parsed events='[]' fd='' timestamp epoch record converted='[]'
    local -a files=()
    AUDIT_QUERY_RC=0
    for file in "$STATE_DIR/events.jsonl.3" "$STATE_DIR/events.jsonl.2" "$STATE_DIR/events.jsonl.1" "$STATE_DIR/events.jsonl"; do
        if [[ -e $file ]]; then
            if [[ ! -f $file || -L $file || ! -r $file ]]; then AUDIT_QUERY_RC=70; continue; fi
            files+=("$file")
        fi
    done
    # Do not create state directories or a lock file when reporting status.
    if [[ -f $STATE_DIR/log.lock && ! -L $STATE_DIR/log.lock ]]; then
        if ! exec {fd}<"$STATE_DIR/log.lock"; then AUDIT_QUERY_RC=70
        elif ! flock -s "$fd"; then AUDIT_QUERY_RC=70; fi
    fi
    if (( ${#files[@]} )); then
        if parsed=$(jq -Rsc 'split("\n") | map(select(length>0) | (try fromjson catch {unparsed:true}))' "${files[@]}"); then
            events=$parsed
        else AUDIT_QUERY_RC=70; fi
    fi
    if [[ -n $fd ]]; then exec {fd}<&-; fi
    AUDIT_LEGACY_COUNT=$(jq '[.[]|select(type=="object" and .action=="backup" and .scope==null)]|length' <<< "$events")
    AUDIT_MALFORMED_COUNT=$(jq '[.[]|select(type!="object" or .unparsed==true)]|length' <<< "$events")
    # Legacy records remain viewable but cannot identify their repository. Only
    # records with an exact canonical scope can contribute to backup evidence.
    parsed=$(jq -c --argjson scope "$scope" '[.[] | select(type=="object" and .schema_version==2 and .action=="backup" and .phase=="end" and .scope==$scope)]' <<< "$events")
    while IFS= read -r record; do
        timestamp=$(jq -r '.timestamp // empty' <<< "$record")
        epoch=null
        if [[ -n $timestamp ]]; then epoch=$(date --date="$timestamp" +%s 2>/dev/null) || epoch=null; fi
        converted=$(jq -c --argjson record "$record" --argjson epoch "$epoch" '. + [$record + {epoch:$epoch}]' <<< "$converted")
    done < <(jq -c '.[]' <<< "$parsed")
    AUDIT_EVENTS=$converted
}

aggregate_status() {
    local json=$1 scope sources='[]' p readable now snapshots='[]' repo_rc=0 repo_state=accessible
    local scheduler scheduler_rc=0 query_rc=0 result snapshot_time_bad=false timestamp epoch record dated='[]'
    scope=$(current_scope)
    now=$(date +%s)
    # shellcheck disable=SC2153 # SOURCES is loaded by config.sh; sources is JSON.
    for p in "${SOURCES[@]}"; do
        readable=false
        [[ ! -d $p || ! -r $p || ! -x $p ]] || readable=true
        sources=$(jq -c --arg p "$p" --argjson readable "$readable" '. + [{path:$p,readable:$readable}]' <<< "$sources")
    done
    # Expected unavailability (not initialized, missing mount or dependency) is
    # reported as data. An attempted query failing on an existing repo is 70.
    if ! require_restic; then repo_state=dependency_missing; repo_rc=69
    elif ! mount_guard; then repo_state=mount_unavailable; repo_rc=65
    elif [[ ! -f $REPOSITORY/config ]]; then repo_state=not_initialized; repo_rc=10
    elif ! password_check; then repo_state=password_unavailable; repo_rc=65
    else
        snapshots=$(restic_cmd snapshots --json) || repo_rc=$?
        if (( repo_rc )); then snapshots='[]'; repo_state=query_failed; query_rc=70
        elif ! jq -e 'type=="array" and all(.[]; (.id|type=="string") and (.paths|type=="array"))' <<< "$snapshots" >/dev/null; then
            snapshots='[]'; repo_state=invalid_response; repo_rc=70; query_rc=70
        fi
    fi
    # Compare real instants, not ISO text: hosts can use different UTC offsets.
    now=$(date +%s)
    while IFS= read -r record; do
        timestamp=$(jq -r '.time // "invalid"' <<< "$record")
        epoch=$(date --date="$timestamp" +%s 2>/dev/null) || epoch=null
        if [[ $epoch == null ]] || (( epoch > now )); then
            if jq -e --argjson scope "$scope" '.hostname==$scope.hostname and (.paths|sort|unique)==$scope.sources' <<< "$record" >/dev/null; then snapshot_time_bad=true; fi
        fi
        dated=$(jq -c --argjson record "$record" --argjson epoch "$epoch" '.+[$record+{_status_epoch:$epoch}]' <<< "$dated")
    done < <(jq -c '.[]' <<< "$snapshots")
    snapshots=$dated
    scheduler=$(scheduler_status_json) || scheduler_rc=$?
    if (( scheduler_rc == 70 )); then query_rc=70; fi
    status_audit "$scope"
    (( AUDIT_QUERY_RC == 0 )) || query_rc=70
    result=$(jq -n --argjson scope "$scope" --argjson sources "$sources" --argjson now "$now" \
        --slurpfile snapshots <(printf '%s\n' "$snapshots") --arg state "$repo_state" --argjson repo_rc "$repo_rc" \
        --argjson scheduler "$scheduler" --slurpfile events <(printf '%s\n' "$AUDIT_EVENTS") \
        --argjson legacy "$AUDIT_LEGACY_COUNT" --argjson malformed "$AUDIT_MALFORMED_COUNT" \
        --argjson max_hours "$(jq '.max_backup_age_hours' <<< "$CONFIG_JSON")" \
        --argjson snapshot_time_bad "$snapshot_time_bad" --argjson query_rc "$query_rc" -f "$APP_ROOT/lib/status.jq") || return 70
    if (( json )); then printf '%s\n' "$result"
    else
        jq -r '"Cấu hình: \(.scope.config_file)\nKho: \(.scope.repository)\nTruy cập kho: \(.repository.state) (mã \(.repository.exit_code))\nNguồn: \(.sources|map(.path + if .readable then " [đọc được]" else " [thiếu/không đọc được]" end)|join(", "))\nSnapshot mới nhất toàn kho: \(.latest_snapshot.id // "không có/không xác định")\nSnapshot đúng host/bộ nguồn: \(.latest_matching_snapshot.id // "không có/không xác định")\nBackup gần nhất đúng phạm vi: \(.last_backup.result // "unknown")\nBackup đầy đủ có bằng chứng: \(.last_full_backup.timestamp // "unknown/unverified")\nĐộ mới: \(.freshness.state); tuổi: \(.freshness.age_seconds // "unknown") giây; ngưỡng: \(.freshness.max_backup_age_hours) giờ\nSystemd: \(.systemd.manager); timer: \(.systemd.timer.state // "unknown"); service: \(.systemd.service.state // "unknown")", (.warnings[] | "Cảnh báo [\(.code)]: \(.message) Hành động: \(.action)")' <<< "$result"
    fi
    return "$query_rc"
}
