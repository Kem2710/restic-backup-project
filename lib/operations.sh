#!/usr/bin/env bash

init_repository() {
    mount_guard || return
    nearest_dir "$REPOSITORY" || return
    if [[ -e $REPOSITORY && ! -d $REPOSITORY ]]; then invalid 'Repository path is not a directory.'; return; fi
    if [[ -f $REPOSITORY/config ]]; then
        password_check || return
        run_restic cat config >/dev/null || return
        printf 'Repository already initialized; existing data preserved.\n'
        RESULT_DETAIL=already_initialized
        return 0
    fi
    if [[ -d $REPOSITORY && -n $(find "$REPOSITORY" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
        invalid 'Refusing to initialize a nonempty directory without a Restic config. Check the path.'; return
    fi
    if [[ ! -e $PASSWORD_FILE ]]; then
        [[ -t 0 ]] || { invalid 'No password file. Run init in a terminal, or provision a private password file before noninteractive use.'; return; }
        local first second
        IFS= read -r -s -p 'New repository password: ' first || return 65
        printf '\n' >&2
        IFS= read -r -s -p 'Confirm password: ' second || return 65
        printf '\n' >&2
        [[ -n $first && $first == "$second" ]] || { unset first second; invalid 'Passwords empty or different; nothing initialized.'; return; }
        private_dir "$(dirname -- "$PASSWORD_FILE")" || return
        # noclobber also prevents overwriting a concurrently created file.
        (set -o noclobber; printf '%s\n' "$first" > "$PASSWORD_FILE") || return 73
        unset first second
        chmod 600 -- "$PASSWORD_FILE"
    fi
    password_check || return
    run_restic init
}

backup_sources() {
    local json=$1 rc=0 summary
    validate_sources || return
    repository_ready || return
    [[ -w $REPOSITORY && -x $REPOSITORY ]] || { invalid 'Repository is not writable.'; return; }
    TASK_TMP=$(mktemp -d "$STATE_DIR/task.XXXXXX") || return 73
    local args=(backup --json)
    [[ -z $EXCLUDE_FILE ]] || args+=(--exclude-file "$EXCLUDE_FILE")
    # Always capture the documented summary so the audit event can identify the
    # snapshot, including an incomplete snapshot when Restic returns status 3.
    restic_cmd "${args[@]}" -- "${SOURCES[@]}" > "$TASK_TMP/backup.jsonl" || rc=$?
    summary=$(jq -c 'select(.message_type == "summary") | {snapshot_id,total_files_processed,total_bytes_processed,data_added}' "$TASK_TMP/backup.jsonl") || summary=''
    RESULT_DETAIL=${summary:-no_summary}
    # shellcheck disable=SC2034 # Consumed by the audit EXIT handler.
    SNAPSHOT_RESULT_ID=$(jq -r '.snapshot_id // empty' <<< "$summary")
    if (( json )); then cat "$TASK_TMP/backup.jsonl"
    elif [[ -n $summary ]]; then
        jq -r '"Snapshot: \(.snapshot_id // "none"); files: \(.total_files_processed // 0); logical bytes: \(.total_bytes_processed // 0); bytes added: \(.data_added // 0)"' <<< "$summary"
    fi
    if (( rc == 0 )); then
        (( json )) || printf 'Backup successful; all source data was read.\n'
    elif (( rc == 3 )); then error 'Backup INCOMPLETE (exit 3). A snapshot may exist, but some files are missing.'
    fi
    restic_hint "$rc"
    return "$rc"
}

validate_snapshot_arg() {
    [[ $1 == latest || $1 =~ ^[a-fA-F0-9]{8,64}$ ]] || { usage_error 'Snapshot must be latest or an 8–64 digit hexadecimal ID/prefix'; return; }
}
resolve_snapshot() {
    local requested=$1 rc=0
    validate_snapshot_arg "$requested" || return
    [[ -n ${TASK_TMP:-} ]] || TASK_TMP=$(mktemp -d "$STATE_DIR/task.XXXXXX")
    restic_cmd snapshots --json "$requested" > "$TASK_TMP/snapshots.json" || rc=$?
    (( rc == 0 )) || { restic_hint "$rc"; return "$rc"; }
    if [[ $(jq 'length' "$TASK_TMP/snapshots.json") != 1 ]]; then
        error 'Snapshot ID not found or ambiguous. Use snapshots to choose a unique ID.'
        [[ ${BACKUPCTL_RESTORE_NEW_TARGET:-0} != 1 ]] || return 66
        return 65
    fi
    SNAPSHOT_ID=$(jq -r '.[0].id' "$TASK_TMP/snapshots.json")
    mapfile -t SNAPSHOT_SOURCES < <(jq -r '.[0].paths[]' "$TASK_TMP/snapshots.json")
}
safe_restore_target() {
    local target=$1 p original
    [[ $target != "$HOME" && $target != /home && $target != /tmp && $target != /mnt && $target != /media ]] || {
        invalid 'Choose a dedicated restore subdirectory.'; return;
    }
    for p in /bin /sbin /boot /dev /etc /lib /lib32 /lib64 /proc /root /run /sys /usr /var \
        "$REPOSITORY" "$PASSWORD_FILE" "$CONFIG_FILE" "$STATE_DIR" "${SOURCES[@]}"; do
        overlap "$target" "$p" && { invalid "Unsafe restore target overlaps protected path: $p"; return; }
    done
    # Old snapshot roots also matter after configuration or source paths change.
    for original in "${SNAPSHOT_SOURCES[@]}"; do
        p=$(canonical "$original") || return
        overlap "$target" "$p" && { invalid "Restore target overlaps an original snapshot source: $p"; return; }
    done
    [[ ! -e $target || ( -d $target && -w $target && -x $target ) ]] || { invalid 'Target is not a writable directory.'; return; }
    if [[ -d $target && -n $(find "$target" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
        invalid 'Restore target must be new or empty (including hidden files).'; return
    fi
    nearest_dir "$target"
}
escape_restic_pattern() {
    local s=$1
    s=${s//\\/\\\\}; s=${s//\*/\\*}; s=${s//\?/\\?}; s=${s//\[/\\[}; s=${s//\]/\\]}
    printf '%s' "$s"
}
restore_snapshot() {
    local requested=$1 target=$2 selected=$3 json=$4 p rc=0 summary='' web_new=${BACKUPCTL_RESTORE_NEW_TARGET:-0}
    repository_ready || return
    resolve_snapshot "$requested" || return
    if [[ -z $target ]]; then
        target="$RESTORE_DIR/restore-$(date +%Y%m%d-%H%M%S)-$$-$RANDOM"
    fi
    if [[ $web_new == 1 ]]; then
        [[ $requested =~ ^[a-f0-9]{64}$ && $target == "$RESTORE_DIR/web-restore-${BACKUPCTL_CORRELATION_ID:-}" &&
           $RESTORE_DIR == "${BACKUPCTL_EXPECTED_RESTORE_ROOT:-}" && ! -L $RESTORE_DIR &&
           ! -e $target && ! -L $target ]] || { invalid 'Unsafe or reused web restore target.'; return; }
        p=$(canonical "${BACKUPCTL_WEB_RUNTIME:-}") || return
        overlap "$RESTORE_DIR" "$p" && { invalid 'Restore target overlaps web runtime.'; return; }
        if [[ -n $selected ]]; then
            [[ /$selected/ != */../* && /$selected/ != */./* ]] || { invalid 'Snapshot path traversal.'; return; }
        fi
        [[ $(canonical "$target") == "$target" ]] || { invalid 'Restore parent changed.'; return; }
    fi
    target=$(canonical "$target") || return
    safe_restore_target "$target" || return
    # shellcheck disable=SC2034 # Snapshot nguồn được ghi trong audit của restore.
    SNAPSHOT_RESULT_ID=$SNAPSHOT_ID
    local args=(restore "$SNAPSHOT_ID" --target "$target" --verify)
    if [[ -n $selected ]]; then
        clean_text "$selected" && [[ $selected == /* ]] || { invalid '--path must be an absolute path inside the snapshot.'; return; }
        p=$(realpath -ms -- "$selected") || return
        [[ $p != / ]] || { invalid 'Omit --path to restore the whole snapshot.'; return; }
        restic_cmd ls --json "$SNAPSHOT_ID" > "$TASK_TMP/files.jsonl" || return
        # Exact node validation prevents an empty restore from being reported as
        # successful. Escape glob metacharacters before passing --include.
        jq -e --arg p "$p" 'select(.struct_type == "node" and .path == $p)' "$TASK_TMP/files.jsonl" >/dev/null || {
            error 'Selected path does not exist in snapshot. Inspect ls --snapshot ID.'
            [[ $web_new != 1 ]] || return 66
            return 65
        }
        args+=(--include "$(escape_restic_pattern "$p")")
    fi
    (( json == 0 )) || args+=(--json)
    # All parameters, snapshot and selection are validated before target creation.
    if [[ $web_new == 1 ]]; then
        mkdir -p -- "$RESTORE_DIR" || return 73
        [[ $(canonical "$RESTORE_DIR") == "$BACKUPCTL_EXPECTED_RESTORE_ROOT" && ! -L $RESTORE_DIR ]] || return 65
        mkdir -- "$target" || return 73
    else mkdir -p -- "$target" || return 73; fi
    if (( json )); then
        run_restic "${args[@]}" > "$TASK_TMP/restore.jsonl" || rc=$?
        summary=$(jq -c 'select(.message_type=="summary") | {total_files,files_restored,total_bytes,bytes_restored,files_skipped,bytes_skipped}' "$TASK_TMP/restore.jsonl") || summary=''
        cat "$TASK_TMP/restore.jsonl"
    else run_restic "${args[@]}" || rc=$?; fi
    # shellcheck disable=SC2034 # Read by the EXIT audit handler.
    RESULT_DETAIL=$(jq -cn --arg snapshot_id "$SNAPSHOT_ID" --arg target "$target" --arg selected "$selected" \
        --argjson rc "$rc" --argjson summary "${summary:-null}" \
        '{snapshot_id:$snapshot_id,target:$target,selected_path:(if $selected=="" then null else $selected end),verified:($rc==0),summary:$summary}')
    (( json )) || printf 'Restore target: %s\nAbsolute snapshot paths are reproduced beneath this directory.\n' "$target"
    return "$rc"
}

retention_policy() {
    local apply=$1 json=$2 key value
    repository_ready || return
    local args=(forget --group-by 'host,paths')
    for key in last daily weekly monthly; do
        value=$(jq -r --arg k "keep_$key" '.retention[$k]' <<< "$CONFIG_JSON")
        (( value == 0 )) || args+=("--keep-$key" "$value")
    done
    if (( apply )); then args+=(--prune)
    else args+=(--dry-run); fi
    (( json == 0 )) || args+=(--json)
    error 'Retention groups ALL repository snapshots by host and source paths; rules apply independently to every group.'
    (( apply )) || error 'Preview only: no snapshots or data will be deleted. Use --apply explicitly to forget and prune.'
    run_restic "${args[@]}"
}
repository_stats() {
    local json=$1 mode=$2 rc=0 physical
    repository_ready || return
    TASK_TMP=$(mktemp -d "$STATE_DIR/task.XXXXXX") || return 73
    restic_cmd stats --json --mode "$mode" > "$TASK_TMP/stats.json" || rc=$?
    (( rc == 0 )) || { restic_hint "$rc"; return "$rc"; }
    physical=$(du -s -B1 -- "$REPOSITORY") || return
    physical=${physical%%$'\t'*}
    jq --arg mode "$mode" --argjson physical "$physical" \
        '{mode:$mode,unit:"bytes",restic:.,repository_allocated_bytes:$physical,meaning:(if $mode == "restore-size" then "Logical file bytes across all snapshots, not physical repository size" else "Unique stored blob bytes reported by Restic; excludes some filesystem/metadata overhead" end)}' \
        "$TASK_TMP/stats.json" > "$TASK_TMP/result.json" || return
    if (( json )); then cat "$TASK_TMP/result.json"
    else jq -r '"Mode: \(.mode)\nRestic total_size: \(.restic.total_size) bytes\nMeaning: \(.meaning)\nRepository allocated on filesystem (du): \(.repository_allocated_bytes) bytes"' "$TASK_TMP/result.json"; fi
}
