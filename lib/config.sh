#!/usr/bin/env bash

config_schema() {
    jq -e '
      def text: type == "string" and length > 0 and (test("[\\x00-\\x1f\\x7f]")|not);
      def count: type == "number" and floor == . and . >= 0 and . <= 1000000;
      type == "object" and
      ((keys - ["max_backup_age_hours"]) | sort) == (["version","sources","repository","password_file","exclude_file","restore_dir","expected_mountpoint","retention"]|sort) and
      ((has("max_backup_age_hours")|not) or (.max_backup_age_hours | count and . > 0)) and
      .version == 1 and
      (.sources | type == "array" and length > 0 and all(.[]; text) and (unique|length) == length) and
      (.repository|text) and (.password_file|text) and (.restore_dir|text) and
      (.exclude_file == null or (.exclude_file|text)) and
      (.expected_mountpoint == null or (.expected_mountpoint|text)) and
      (.retention | type == "object" and (keys|sort) == (["keep_last","keep_daily","keep_weekly","keep_monthly"]|sort) and all(.[];count) and ([.[]]|add) > 0)
    ' "$1" >/dev/null || { invalid 'Invalid JSON configuration/schema or empty retention policy. See config/example.json.'; return; }
}
normalize_config() {
    local json=$1 key p normalized sources='[]'
    config_schema "$json" || return
    while IFS= read -r p; do
        normalized=$(canonical "$p") || return
        sources=$(jq -cn --argjson a "$sources" --arg p "$normalized" '$a + [$p]')
    done < <(jq -r '.sources[]' "$json")
    CONFIG_JSON=$(jq --argjson sources "$sources" '.sources=$sources | .max_backup_age_hours //= 48' "$json") || return
    for key in repository password_file restore_dir exclude_file expected_mountpoint; do
        p=$(jq -r --arg key "$key" '.[$key] // empty' <<< "$CONFIG_JSON")
        [[ -n $p ]] || continue
        normalized=$(canonical "$p") || return
        CONFIG_JSON=$(jq --arg key "$key" --arg p "$normalized" '.[$key]=$p' <<< "$CONFIG_JSON") || return
    done
}
assign_config() {
    mapfile -t SOURCES < <(jq -r '.sources[]' <<< "$CONFIG_JSON")
    REPOSITORY=$(jq -r '.repository' <<< "$CONFIG_JSON")
    PASSWORD_FILE=$(jq -r '.password_file' <<< "$CONFIG_JSON")
    RESTORE_DIR=$(jq -r '.restore_dir' <<< "$CONFIG_JSON")
    EXCLUDE_FILE=$(jq -r '.exclude_file // empty' <<< "$CONFIG_JSON")
    EXPECTED_MOUNT=$(jq -r '.expected_mountpoint // empty' <<< "$CONFIG_JSON")
}
validate_layout() {
    local s other protected gitroot
    [[ $REPOSITORY != / && $PASSWORD_FILE != / ]] || { invalid 'Repository/password path cannot be root.'; return; }
    if [[ -n $EXPECTED_MOUNT ]]; then
        if [[ $EXPECTED_MOUNT == / ]] || ! within "$REPOSITORY" "$EXPECTED_MOUNT"; then
            invalid 'Repository must be inside the expected mountpoint (which cannot be /).'; return;
        fi
    fi
    for s in "${SOURCES[@]}"; do
        overlap "$s" "$REPOSITORY" && { invalid "Source and repository overlap: $s"; return; }
        for protected in "$PASSWORD_FILE" "$CONFIG_FILE" "$STATE_DIR" "$RESTORE_DIR"; do
            overlap "$s" "$protected" && { invalid "Source overlaps password/config/state/restore path: $s and $protected. Choose narrower sources or move that path."; return; }
        done
        for other in "${SOURCES[@]}"; do
            if [[ $s != "$other" ]] && within "$s" "$other"; then invalid 'Source directories must not overlap.'; return; fi
        done
    done
    for protected in "$PASSWORD_FILE" "$CONFIG_FILE" "$STATE_DIR" "$RESTORE_DIR"; do
        overlap "$REPOSITORY" "$protected" && { invalid "Repository overlaps application metadata/restore path: $protected"; return; }
    done
    for protected in "$PASSWORD_FILE" "$CONFIG_FILE" "$STATE_DIR"; do
        overlap "$RESTORE_DIR" "$protected" && { invalid 'Default restore directory overlaps application metadata.'; return; }
    done
    if overlap "$PASSWORD_FILE" "$CONFIG_FILE" || overlap "$PASSWORD_FILE" "$STATE_DIR" || overlap "$CONFIG_FILE" "$STATE_DIR"; then
        invalid 'Password, config and application state paths must not overlap.'; return
    fi
    within "$PASSWORD_FILE" "$APP_ROOT" && { invalid 'Password file must be outside the project checkout.'; return; }
    # Walk actual Git metadata (HEAD), including .git files used by worktrees.
    # Empty sandbox .git placeholder directories are not Git repositories.
    gitroot=$(dirname -- "$PASSWORD_FILE")
    while [[ $gitroot != / ]]; do
        if [[ -f $gitroot/.git || -f $gitroot/.git/HEAD ]]; then invalid 'Password file must be outside every Git working tree.'; return; fi
        gitroot=$(dirname -- "$gitroot")
    done
    if [[ -n $EXCLUDE_FILE ]]; then
        [[ $EXCLUDE_FILE != "$PASSWORD_FILE" ]] || { invalid 'Exclude file cannot be the password file.'; return; }
        within "$EXCLUDE_FILE" "$REPOSITORY" && { invalid 'Exclude file cannot be inside repository.'; return; }
    fi
    return 0
}
validate_sources() {
    local s
    if [[ -n $EXCLUDE_FILE && ( ! -f $EXCLUDE_FILE || ! -r $EXCLUDE_FILE ) ]]; then invalid "Exclude file is not readable: $EXCLUDE_FILE"; return; fi
    for s in "${SOURCES[@]}"; do
        [[ -d $s && -r $s && -x $s ]] || { invalid "Source directory missing/unreadable: $s. Restore commands still work when sources are missing."; return; }
    done
}
load_config() {
    [[ -f $CONFIG_FILE && -r $CONFIG_FILE ]] || { invalid "Configuration missing: $CONFIG_FILE. Run configure first."; return; }
    normalize_config "$CONFIG_FILE" || return
    assign_config
    validate_layout
}
save_config() {
    local parent tmp
    parent=$(dirname -- "$CONFIG_FILE")
    [[ ! -L $CONFIG_FILE ]] || { invalid 'Config cannot be a symlink.'; return; }
    mkdir -p -- "$parent" || return 73
    tmp=$(mktemp "$parent/.backupctl-config.XXXXXX") || return 73
    if ! printf '%s\n' "$CONFIG_JSON" > "$tmp" || ! chmod 600 "$tmp" || ! mv -f -- "$tmp" "$CONFIG_FILE"; then
        rm -f -- "$tmp"; return 73
    fi
    printf 'Configuration saved: %s\n' "$CONFIG_FILE"
}
configure() {
    local key val base='' sources='[]' replace_sources=0 from='' tmp
    # Parse into a JSON patch. User data is always jq --arg, never jq code.
    local patch='{}'
    while (( $# )); do
        case $1 in
            --from) need_value "$@" || return; from=$2; shift 2 ;;
            --source) need_value "$@" || return
                sources=$(jq -cn --argjson a "$sources" --arg p "$2" '$a+[$p]'); replace_sources=1; shift 2 ;;
            --repository|--password-file|--restore-dir|--exclude-file|--mountpoint)
                need_value "$@" || return
                key=${1#--}; key=${key//-/_}; [[ $key != mountpoint ]] || key=expected_mountpoint
                val=$2
                if [[ ( $key == exclude_file || $key == expected_mountpoint ) && $val == none ]]; then
                    patch=$(jq --arg key "$key" '.[$key]=null' <<< "$patch")
                else patch=$(jq --arg key "$key" --arg val "$val" '.[$key]=$val' <<< "$patch"); fi
                shift 2 ;;
            --keep-last|--keep-daily|--keep-weekly|--keep-monthly)
                need_value "$@" || return
                key=${1#--}; key=${key//-/_}; val=$2
                [[ $val =~ ^(0|[1-9][0-9]{0,6})$ ]] || { invalid "Invalid retention count: $val"; return; }
                patch=$(jq --arg key "$key" --argjson val "$val" '.retention[$key]=$val' <<< "$patch"); shift 2 ;;
            --max-backup-age-hours)
                need_value "$@" || return; val=$2
                [[ $val =~ ^[1-9][0-9]{0,6}$ ]] || { invalid 'max_backup_age_hours must be a positive integer (1..1000000).'; return; }
                patch=$(jq --argjson val "$val" '.max_backup_age_hours=$val' <<< "$patch"); shift 2 ;;
            *) usage_error "Unknown configure option: $1"; return ;;
        esac
    done
    if [[ -n $from ]]; then
        [[ -f $from ]] || { invalid 'Import file does not exist.'; return; }
        base=$(cat -- "$from") || return
    elif [[ -f $CONFIG_FILE ]]; then base=$(cat -- "$CONFIG_FILE") || return
    else
        base=$(jq -cn --arg pass "$(dirname -- "$CONFIG_FILE")/password" --arg restore "$HOME/backupctl-restores" \
            '{version:1,sources:[],repository:"",password_file:$pass,restore_dir:$restore,exclude_file:null,expected_mountpoint:null,retention:{keep_last:7,keep_daily:7,keep_weekly:4,keep_monthly:6}}')
    fi
    CONFIG_JSON=$(jq -n --argjson base "$base" --argjson patch "$patch" '$base * $patch') || { invalid 'Cannot parse configuration.'; return; }
    if (( replace_sources )); then CONFIG_JSON=$(jq --argjson s "$sources" '.sources=$s' <<< "$CONFIG_JSON"); fi
    tmp=$(mktemp) || return 73
    printf '%s\n' "$CONFIG_JSON" > "$tmp"
    if ! normalize_config "$tmp"; then rm -f -- "$tmp"; return 65; fi
    rm -f -- "$tmp"
    assign_config
    validate_layout || return
    validate_sources || return
    nearest_dir "$REPOSITORY" || return
    nearest_dir "$RESTORE_DIR" || return
    nearest_dir "$(dirname -- "$PASSWORD_FILE")" || return
    start_audit || return
    save_config
}
