#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
TEST_DIR=$(mktemp -d /tmp/backupctl-status.XXXXXX)
export XDG_CONFIG_HOME="$TEST_DIR/xdg-config" XDG_STATE_HOME="$TEST_DIR/state"
export BACKUPCTL_RESTIC=${BACKUPCTL_RESTIC:-$(command -v restic)}
mkdir -p "$TEST_DIR/bin" "$TEST_DIR/data one" "$TEST_DIR/data two" "$TEST_DIR/secure"
cp "$ROOT/tests/fixtures/systemctl" "$TEST_DIR/bin/systemctl"
chmod 755 "$TEST_DIR/bin/systemctl"
export PATH="$TEST_DIR/bin:$PATH" MOCK_SYSTEMD_CASE=disabled
passed=0
cleanup() {
    local rc=$?
    chmod -R u+rwX "$TEST_DIR"
    if (( rc == 0 )) && [[ ${KEEP_TEST_ARTIFACTS:-0} != 1 ]]; then rm -rf -- "$TEST_DIR"
    else printf 'Status test artifacts: %s\n' "$TEST_DIR" >&2; fi
}
trap cleanup EXIT
trap 'printf "FAIL status line %s, rc=%s\n" "$LINENO" "$?" >&2' ERR
pass() { passed=$((passed+1)); printf 'ok status %02d - %s\n' "$passed" "$1"; }
ctl() { bash "$ROOT/backupctl.sh" --config "$TEST_DIR/config.json" "$@"; }
expect_rc() {
    local expected=$1 rc=0; shift
    "$@" > "$TEST_DIR/out" 2> "$TEST_DIR/err" || rc=$?
    [[ $rc == "$expected" ]] || { cat "$TEST_DIR/err" >&2; printf 'Expected %s got %s\n' "$expected" "$rc" >&2; return 1; }
}
assert_status() { ctl status --json > "$TEST_DIR/status.json"; jq -e "$1" "$TEST_DIR/status.json" >/dev/null; }
edit_config() { jq "$1" "$TEST_DIR/config.json" > "$TEST_DIR/config.new"; mv "$TEST_DIR/config.new" "$TEST_DIR/config.json"; }
log_file="$XDG_STATE_HOME/backupctl/events.jsonl"
printf 'test-password-only\n' > "$TEST_DIR/secure/password"
printf 'one\n' > "$TEST_DIR/data one/file"
printf 'two\n' > "$TEST_DIR/data two/file"
ctl configure --source "$TEST_DIR/data one" --source "$TEST_DIR/data two" \
    --repository "$TEST_DIR/repo" --password-file "$TEST_DIR/secure/password" --restore-dir "$TEST_DIR/restores" >/dev/null
assert_status '.freshness.state=="never-backed-up" and .repository.state=="not_initialized"'
[[ ! -e $TEST_DIR/repo ]]
ctl status > "$TEST_DIR/status.txt"
grep -q 'Cấu hình:' "$TEST_DIR/status.txt"
pass 'status text/JSON before init, no implicit repository creation'
edit_config 'del(.max_backup_age_hours)'
assert_status '.freshness.max_backup_age_hours==48'
cfg_hash=$(sha256sum < "$TEST_DIR/config.json")
expect_rc 65 ctl configure --max-backup-age-hours 0
expect_rc 65 ctl configure --max-backup-age-hours -1
expect_rc 65 ctl configure --max-backup-age-hours 1.5
[[ $cfg_hash == "$(sha256sum < "$TEST_DIR/config.json")" ]]
pass 'legacy config defaults to 48; invalid age updates leave original intact'
ctl init >/dev/null
assert_status '.freshness.state=="never-backed-up" and .latest_snapshot==null and .repository.accessible'
ctl backup >/dev/null
assert_status '.freshness.state=="fresh" and .last_full_backup.exit_code==0 and .last_full_backup.snapshot_id==.latest_matching_snapshot.id'
cp "$log_file" "$TEST_DIR/original-audit"
latest_id=$(jq -r '.latest_snapshot.id' "$TEST_DIR/status.json")
repo_config_hash=$(sha256sum < "$TEST_DIR/repo/config")
pass 'real complete backup is fresh only with matching scoped audit and snapshot'

# Clock injection is confined to copied fixtures: no system clock/log is edited.
old_time=$(date --date='72 hours ago' --iso-8601=seconds)
jq -c --arg timestamp "$old_time" 'if .action=="backup" then .timestamp=$timestamp else . end' "$TEST_DIR/original-audit" > "$log_file"
assert_status '.freshness.state=="overdue" and .freshness.age_seconds>48*3600'
future_time=$(date --date='72 hours' --iso-8601=seconds)
jq -c --arg timestamp "$future_time" 'if .action=="backup" then .timestamp=$timestamp else . end' "$TEST_DIR/original-audit" > "$log_file"
assert_status '.freshness.state=="unknown" and .freshness.age_seconds==null and any(.warnings[]; .code=="audit_timestamp_anomaly")'
cp "$TEST_DIR/original-audit" "$log_file"
pass 'old/future audit fixtures classify overdue/unknown without changing system time'

jq -c 'del(.scope,.schema_version,.snapshot_id)' "$TEST_DIR/original-audit" > "$log_file"
assert_status '.freshness.state=="unknown" and .audit.legacy_backup_events>0 and .last_full_backup==null'
pass 'legacy unscoped logs remain readable but do not prove full success'
for field in repository config_file hostname; do
    jq -c --arg field "$field" 'if .scope!=null then .scope[$field]="other-scope" else . end' "$TEST_DIR/original-audit" > "$log_file"
    assert_status '.last_backup==null and .last_full_backup==null and .freshness.state=="unknown"'
done
jq -c 'if .scope!=null then .scope.sources=["/other/source"] else . end' "$TEST_DIR/original-audit" > "$log_file"
assert_status '.last_full_backup==null and .freshness.state=="unknown"'
jq -c 'if .action=="backup" then .snapshot_id=("a"*64) else . end' "$TEST_DIR/original-audit" > "$log_file"
assert_status '.last_full_backup==null and .freshness.state=="unknown"'
pass 'wrong repository/config/host/sources or absent snapshot IDs cannot prove success'
cp "$TEST_DIR/original-audit" "$log_file.1"
: > "$log_file"
assert_status '.freshness.state=="fresh"'
rm "$log_file.1"
assert_status '.freshness.state=="unknown" and .latest_matching_snapshot!=null'
printf 'not JSON\n' > "$log_file"
assert_status '.audit.malformed_records==1 and .freshness.state=="unknown"'
cp "$TEST_DIR/original-audit" "$log_file"
jq -cs 'map(select(.action=="backup" and .phase=="end")) | first as $event | range(0;120) | $event+{detail:("x"*1500)}' "$TEST_DIR/original-audit" > "$log_file"
(( $(stat -c %s "$log_file") > 131072 ))
assert_status '.freshness.state=="fresh" and .audit.matching_events==120'
cp "$TEST_DIR/original-audit" "$log_file"
pass 'rotated/large log evidence is read; lost/malformed history never defaults to fresh'

TZ=UTC "$BACKUPCTL_RESTIC" --cache-dir "$TEST_DIR/direct-cache" --repo "$TEST_DIR/repo" --password-file "$TEST_DIR/secure/password" \
    backup --quiet --host different-host -- "$TEST_DIR/data one" >/dev/null
assert_status '.latest_snapshot.hostname=="different-host" and .latest_matching_snapshot.hostname!= "different-host" and .freshness.state=="fresh"'
ctl configure --source "$TEST_DIR/data two" >/dev/null
assert_status '.latest_snapshot!=null and .latest_matching_snapshot==null and .last_backup==null and .freshness.state=="never-backed-up"'
ctl configure --source "$TEST_DIR/data two" --source "$TEST_DIR/data one" >/dev/null
assert_status '.freshness.state=="fresh"'
pass 'global snapshot is separate; exact source set comparison ignores order but rejects other sets'

if (( EUID != 0 )); then
    printf 'not readable\n' > "$TEST_DIR/data two/private"
    chmod 000 "$TEST_DIR/data two/private"
    expect_rc 3 ctl backup
    assert_status '.last_backup.result=="incomplete" and .last_backup.exit_code==3 and .last_full_backup.snapshot_id!="" and any(.warnings[]; .code=="last_backup_incomplete")'
    jq -c 'select(.action!="backup" or .result!="success")' "$log_file" > "$TEST_DIR/incomplete-only"
    cp "$log_file" "$TEST_DIR/with-complete"
    cp "$TEST_DIR/incomplete-only" "$log_file"
    assert_status '.freshness.state=="unknown" and .last_full_backup==null'
    cp "$TEST_DIR/with-complete" "$log_file"
    chmod 600 "$TEST_DIR/data two/private"
    pass 'real exit 3 is incomplete; it never becomes full-success evidence'
else printf '# SKIP unreadable-file status test as root\n'; fi
mv "$TEST_DIR/data one" "$TEST_DIR/data saved"
assert_status 'any(.sources[]; .readable==false) and .repository.accessible'
ctl restore --snapshot "$latest_id" --target "$TEST_DIR/recovered" >/dev/null
cmp "$TEST_DIR/data saved/file" "$TEST_DIR/recovered$TEST_DIR/data one/file"
mv "$TEST_DIR/data saved" "$TEST_DIR/data one"
pass 'status and recovery still work when a source has been deleted'
printf '*.tmp\n' > "$TEST_DIR/data one/excludes"
ctl configure --exclude-file "$TEST_DIR/data one/excludes" >/dev/null
mv "$TEST_DIR/data one" "$TEST_DIR/data saved"
assert_status '.repository.accessible and any(.sources[]; .readable==false)'
ctl restore --snapshot "$latest_id" --target "$TEST_DIR/recovered-without-excludes" >/dev/null
mv "$TEST_DIR/data saved" "$TEST_DIR/data one"
ctl configure --exclude-file none >/dev/null
pass 'missing source also containing the exclude file does not prevent status or restore'

for scenario in missing disabled waiting running succeeded failed; do
    export MOCK_SYSTEMD_CASE=$scenario
    ctl schedule status --json > "$TEST_DIR/scheduler.json"
    jq -e '.manager=="reachable" and .query_exit_code==0' "$TEST_DIR/scheduler.json" >/dev/null
    case $scenario in
        missing) jq -e '.timer.state=="not_installed" and .service.state=="not_installed"' "$TEST_DIR/scheduler.json" >/dev/null ;;
        disabled) jq -e '.timer.unit_file_state=="disabled" and .timer.next_trigger==null and .service.state=="not_run_in_current_manager" and .service.last_start==null' "$TEST_DIR/scheduler.json" >/dev/null ;;
        waiting) jq -e '.timer.state=="waiting" and .timer.unit_file_state=="enabled"' "$TEST_DIR/scheduler.json" >/dev/null ;;
        running) jq -e '.service.state=="running"' "$TEST_DIR/scheduler.json" >/dev/null ;;
        succeeded) jq -e '.service.state=="succeeded" and .service.active_state=="inactive"' "$TEST_DIR/scheduler.json" >/dev/null ;;
        failed) jq -e '.service.state=="failed" and .service.exit_code==3' "$TEST_DIR/scheduler.json" >/dev/null ;;
    esac
done
pass 'mock systemd: missing, disabled, waiting, never run, running, inactive-success and failed; all queries exit 0'
for scenario in unreachable query_failed; do
    export MOCK_SYSTEMD_CASE=$scenario
    expect_rc 70 ctl schedule status --json
    jq -e '.query_exit_code==70' "$TEST_DIR/out" >/dev/null
    expect_rc 70 ctl status --json
    jq -e '.query_exit_code==70 and .repository.accessible and .latest_matching_snapshot!=null' "$TEST_DIR/out" >/dev/null
done
pass 'real query failures return 70 with valid JSON and other component results'
export MOCK_SYSTEMD_CASE=disabled
cp "$TEST_DIR/secure/password" "$TEST_DIR/saved-password"
printf 'wrong test password\n' > "$TEST_DIR/secure/password"
expect_rc 70 ctl status --json
jq -e '.repository.state=="query_failed" and .repository.exit_code==12 and .freshness.state=="unknown"' "$TEST_DIR/out" >/dev/null
mv "$TEST_DIR/saved-password" "$TEST_DIR/secure/password"
pass 'real Restic query errors preserve component status and never claim freshness'
mkdir "$TEST_DIR/no-systemd"
for name in bash jq flock realpath sha256sum stat mktemp date tail mv chmod mkdir find du cat dirname id rm rmdir sed head uname; do
    ln -s "$(command -v "$name")" "$TEST_DIR/no-systemd/$name"
done
PATH="$TEST_DIR/no-systemd" ctl status --json > "$TEST_DIR/no-systemd.json"
jq -e '.systemd.manager=="not_available" and .repository.accessible and .query_exit_code==0' "$TEST_DIR/no-systemd.json" >/dev/null
pass 'missing systemctl is a warning and other component status remains usable'
"$BACKUPCTL_RESTIC" --cache-dir "$TEST_DIR/direct-cache" --repo "$TEST_DIR/repo" --password-file "$TEST_DIR/secure/password" \
    backup --quiet --time "$(date --date='72 hours' '+%Y-%m-%d %H:%M:%S')" -- "$TEST_DIR/data one" "$TEST_DIR/data two" >/dev/null
assert_status '.freshness.state=="unknown" and any(.warnings[]; .code=="snapshot_timestamp_anomaly")'
pass 'real snapshot with a future timestamp is detected and never classified fresh'
before=$(ctl snapshots --json | jq length)
log_hash=$(sha256sum < "$log_file")
assert_status '.repository.accessible'
[[ $(ctl snapshots --json | jq length) == "$before" && $repo_config_hash == "$(sha256sum < "$TEST_DIR/repo/config")" ]]
# snapshots itself is audited, so compare status alone against its immediate log.
log_hash=$(sha256sum < "$log_file")
ctl status --json >/dev/null
[[ $log_hash == "$(sha256sum < "$log_file")" ]]
pass 'status never writes audit, changes config/repository or creates a snapshot'
printf '# PASS: %s status groups (systemd mocked; repository operations use real Restic)\n' "$passed"
