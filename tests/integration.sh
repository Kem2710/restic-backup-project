#!/usr/bin/env bash
# Real Restic integration tests. Only synthetic data in a new /tmp directory.
set -Eeuo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
TEST_DIR=$(mktemp -d /tmp/backupctl-integration.XXXXXX)
export XDG_CONFIG_HOME="$TEST_DIR/xdg-config" XDG_STATE_HOME="$TEST_DIR/state"
export BACKUPCTL_RESTIC=${BACKUPCTL_RESTIC:-$(command -v restic)}
[[ -x $BACKUPCTL_RESTIC ]] || { printf 'Restic missing. Install dependencies first.\n' >&2; exit 69; }
passed=0
cleanup() {
    local rc=$?
    chmod -R u+rwX "$TEST_DIR"
    if (( rc == 0 )) && [[ ${KEEP_TEST_ARTIFACTS:-0} != 1 ]]; then rm -rf -- "$TEST_DIR"
    else printf 'Test artifacts: %s\n' "$TEST_DIR" >&2; fi
}
trap cleanup EXIT
trap 'printf "FAIL at line %s (exit %s)\n" "$LINENO" "$?" >&2' ERR
pass() { passed=$((passed+1)); printf 'ok %02d - %s\n' "$passed" "$1"; }
ctl() { bash "$ROOT/backupctl.sh" --config "$TEST_DIR/config.json" "$@"; }
expect_rc() {
    local expected=$1 rc=0; shift
    "$@" > "$TEST_DIR/last.stdout" 2> "$TEST_DIR/last.stderr" || rc=$?
    if [[ $rc != "$expected" ]]; then
        printf 'Expected exit %s; got %s: %s\n' "$expected" "$rc" "$*" >&2
        cat "$TEST_DIR/last.stderr" >&2; return 1
    fi
}
count_snapshots() { ctl snapshots --json | jq length; }
same() { [[ $(sha256sum < "$1") == "$(sha256sum < "$2")" ]]; }

printf '# Ubuntu/Restic integration; %s\n' "$("$BACKUPCTL_RESTIC" version)"
mkdir -p "$TEST_DIR/source one/subfolder" "$TEST_DIR/source two" "$TEST_DIR/secure"
printf 'old document\n' > "$TEST_DIR/source one/document.txt"
printf 'nested old content\n' > "$TEST_DIR/source one/subfolder/note.txt"
printf 'do not back up\n' > "$TEST_DIR/source one/skip.tmp"
printf 'sample=yes\n' > "$TEST_DIR/source two/app.conf"
printf 'literal pattern chars\n' > "$TEST_DIR/source one/literal[1]*?.txt"
printf 'synthetic-test-password\n' > "$TEST_DIR/secure/password"
printf '*.tmp\n' > "$TEST_DIR/excludes"
chmod 600 "$TEST_DIR/secure/password"
cp "$TEST_DIR/source one/document.txt" "$TEST_DIR/expected-old"

ctl configure --source "$TEST_DIR/source one" --source "$TEST_DIR/source two" \
    --repository "$TEST_DIR/repository" --password-file "$TEST_DIR/secure/password" \
    --restore-dir "$TEST_DIR/restores" --exclude-file "$TEST_DIR/excludes" >/dev/null
ctl config validate >/dev/null
[[ $(stat -c %a "$TEST_DIR/config.json") == 600 ]]
pass 'create and validate JSON config with two sources and spaces; mode 600'
expect_rc 10 ctl backup
[[ ! -e $TEST_DIR/repository ]]
pass 'backup refuses missing repository without auto-initializing'
ctl init > "$TEST_DIR/init.out"
repo_hash=$(sha256sum < "$TEST_DIR/repository/config")
ctl init > "$TEST_DIR/init-again.out"
[[ $repo_hash == "$(sha256sum < "$TEST_DIR/repository/config")" ]]
pass 'explicit init is repeatable and preserves repository config'
ctl backup --json > "$TEST_DIR/first-backup.jsonl"
jq -e 'select(.message_type=="summary" and .snapshot_id != null)' "$TEST_DIR/first-backup.jsonl" >/dev/null
[[ $(count_snapshots) == 1 ]]
old_id=$(ctl snapshots --json | jq -r '.[0].id')
ctl ls --snapshot "$old_id" --json > "$TEST_DIR/files.jsonl"
jq -e --arg p "$TEST_DIR/source two/app.conf" 'select(.path==$p)' "$TEST_DIR/files.jsonl" >/dev/null
if grep -q 'skip.tmp' "$TEST_DIR/files.jsonl"; then exit 1; fi
pass 'real backup reads both sources; excludes *.tmp; JSON lists snapshot nodes'

printf 'new document, second version\n' > "$TEST_DIR/source one/document.txt"
printf 'new file\n' > "$TEST_DIR/source two/new.txt"
ctl backup > "$TEST_DIR/second-backup.out"
[[ $(count_snapshots) == 2 ]]
pass 'second real backup creates a different snapshot'
ctl init >/dev/null
[[ $(count_snapshots) == 2 && $repo_hash == "$(sha256sum < "$TEST_DIR/repository/config")" ]]
pass 'repeated init after backups preserves both snapshots and repository identity'
ctl restore --snapshot "$old_id" --target "$TEST_DIR/restore old" >/dev/null
same "$TEST_DIR/expected-old" "$TEST_DIR/restore old$TEST_DIR/source one/document.txt"
[[ ! -e $TEST_DIR/restore\ old$TEST_DIR/source\ two/new.txt ]]
ctl restore --snapshot latest --target "$TEST_DIR/restore latest" --json > "$TEST_DIR/restore.jsonl"
jq -e . "$TEST_DIR/restore.jsonl" >/dev/null
same "$TEST_DIR/source one/document.txt" "$TEST_DIR/restore latest$TEST_DIR/source one/document.txt"
same "$TEST_DIR/source two/new.txt" "$TEST_DIR/restore latest$TEST_DIR/source two/new.txt"
pass 'old and latest restores match SHA-256 and preserve absolute path hierarchy'
ctl restore --snapshot "$old_id" --target "$TEST_DIR/one file" --path "$TEST_DIR/source one/document.txt" >/dev/null
same "$TEST_DIR/expected-old" "$TEST_DIR/one file$TEST_DIR/source one/document.txt"
[[ ! -e $TEST_DIR/one\ file$TEST_DIR/source\ two/app.conf ]]
ctl restore --snapshot latest --target "$TEST_DIR/one directory" --path "$TEST_DIR/source one/subfolder" >/dev/null
same "$TEST_DIR/source one/subfolder/note.txt" "$TEST_DIR/one directory$TEST_DIR/source one/subfolder/note.txt"
pass 'selected file and directory restore only the selected data'
ctl restore --snapshot latest --target "$TEST_DIR/literal restore" --path "$TEST_DIR/source one/literal[1]*?.txt" >/dev/null
same "$TEST_DIR/source one/literal[1]*?.txt" "$TEST_DIR/literal restore$TEST_DIR/source one/literal[1]*?.txt"
pass 'literal glob characters in selected filenames are escaped correctly'
ctl restore --snapshot latest >/dev/null
[[ $(find "$TEST_DIR/restores" -mindepth 1 -maxdepth 1 -type d | wc -l) == 1 ]]
pass 'default restore creates a unique new target'

cfg_hash=$(sha256sum < "$TEST_DIR/config.json")
expect_rc 65 ctl configure --source "$TEST_DIR/absent"
[[ $cfg_hash == "$(sha256sum < "$TEST_DIR/config.json")" ]]
expect_rc 65 ctl configure --repository "$TEST_DIR/source one/repo"
expect_rc 65 ctl configure --repository "$TEST_DIR"
ln -s "$TEST_DIR/source one" "$TEST_DIR/source-alias"
expect_rc 65 ctl configure --repository "$TEST_DIR/source-alias/repo"
expect_rc 65 ctl configure --keep-last 0 --keep-daily 0 --keep-weekly 0 --keep-monthly 0
expect_rc 65 ctl configure --keep-last -1
expect_rc 65 ctl configure --keep-last 1.5
expect_rc 65 ctl configure --repository relative/path
expect_rc 65 ctl configure --password-file "$ROOT/password"
expect_rc 65 ctl configure --password-file "$XDG_STATE_HOME/backupctl/events.jsonl"
expect_rc 65 ctl configure --source "$TEST_DIR/source one" --source "$TEST_DIR/source one/subfolder"
mkdir -p "$TEST_DIR/git-work/.git"
printf 'ref: refs/heads/main\n' > "$TEST_DIR/git-work/.git/HEAD"
expect_rc 65 ctl configure --password-file "$TEST_DIR/git-work/password"
jq '. + {unknown_field: true}' "$TEST_DIR/config.json" > "$TEST_DIR/invalid-config.json"
expect_rc 65 ctl configure --from "$TEST_DIR/invalid-config.json"
jq '.repository="$(touch SHOULD_NOT_EXIST)"' "$TEST_DIR/config.json" > "$TEST_DIR/injection-config.json"
expect_rc 65 ctl configure --from "$TEST_DIR/injection-config.json"
[[ ! -e $ROOT/SHOULD_NOT_EXIST ]]
[[ $cfg_hash == "$(sha256sum < "$TEST_DIR/config.json")" ]]
pass 'invalid updates preserve config: missing/overlapping paths, password in Git/state, unknown fields, empty retention and literal shell text'
expect_rc 64 ctl backup --unknown
expect_rc 64 ctl restore --snapshot=-bad
expect_rc 64 ctl restore --snapshot latest --target
expect_rc 64 ctl ls --snapshot xyz
expect_rc 64 ctl retention --dry-run --apply
expect_rc 64 ctl stats --mode fake
expect_rc 64 ctl schedule status --calendar daily
pass 'CLI rejects malformed/missing/irrelevant arguments'

for target in "$TEST_DIR/source one" "$TEST_DIR/source one/nested" "$TEST_DIR/repository/sub" "$TEST_DIR" /etc /var/tmp/restore / /tmp; do
    expect_rc 65 ctl restore --snapshot latest --target "$target"
done
ln -s "$TEST_DIR/source one" "$TEST_DIR/unsafe-link"
expect_rc 65 ctl restore --snapshot latest --target "$TEST_DIR/unsafe-link/new"
mkdir "$TEST_DIR/nonempty"
touch "$TEST_DIR/nonempty/.hidden"
expect_rc 65 ctl restore --snapshot latest --target "$TEST_DIR/nonempty"
expect_rc 65 ctl restore --snapshot latest --target "$TEST_DIR/no-selection" --path /does/not/exist
[[ ! -e $TEST_DIR/no-selection ]]
expect_rc 65 ctl restore --snapshot deadbeef --target "$TEST_DIR/invalid-id"
[[ ! -e $TEST_DIR/invalid-id ]]
pass 'restore blocks unsafe/overlapping/nonempty targets and validates snapshot/selection before creation'

mv "$TEST_DIR/source one" "$TEST_DIR/source saved"
expect_rc 65 ctl backup
ctl restore --snapshot "$old_id" --target "$TEST_DIR/disaster restore" >/dev/null
same "$TEST_DIR/expected-old" "$TEST_DIR/disaster restore$TEST_DIR/source one/document.txt"
mv "$TEST_DIR/source saved" "$TEST_DIR/source one"
pass 'missing sources stop backup but do not prevent recovery'
mkdir "$TEST_DIR/new source"
ctl configure --source "$TEST_DIR/new source" >/dev/null
expect_rc 65 ctl restore --snapshot "$old_id" --target "$TEST_DIR/source one/unsafe-restore"
ctl configure --source "$TEST_DIR/source one" --source "$TEST_DIR/source two" >/dev/null
pass 'original snapshot source roots remain protected after configuration changes'
cp "$TEST_DIR/secure/password" "$TEST_DIR/secure/original"
printf 'wrong-synthetic-password\n' > "$TEST_DIR/secure/password"
expect_rc 12 ctl backup
expect_rc 12 ctl init
[[ $repo_hash == "$(sha256sum < "$TEST_DIR/repository/config")" ]]
mv "$TEST_DIR/secure/original" "$TEST_DIR/secure/password"
pass 'wrong password propagates Restic exit 12 and never reinitializes repository'
chmod 644 "$TEST_DIR/secure/password"
expect_rc 65 ctl backup
chmod 600 "$TEST_DIR/secure/password"
pass 'insecure password permissions are refused'

key=$(printf '%s' "$TEST_DIR/repository" | sha256sum); key=${key%% *}
exec {test_lock}>"/tmp/backupctl-locks-$(id -u)/$key.lock"
flock "$test_lock"
expect_rc 75 ctl backup
expect_rc 75 ctl retention --apply
cp "$TEST_DIR/config.json" "$TEST_DIR/second-config.json"
expect_rc 75 bash "$ROOT/backupctl.sh" --config "$TEST_DIR/second-config.json" backup
flock -u "$test_lock"
exec {test_lock}>&-
pass 'flock prevents overlapping app tasks across different configurations of one repository'
mkdir "$TEST_DIR/unmounted"
ctl configure --repository "$TEST_DIR/unmounted/repo" --mountpoint "$TEST_DIR/unmounted" >/dev/null
expect_rc 65 ctl init
expect_rc 65 ctl backup
[[ ! -e $TEST_DIR/unmounted/repo ]]
ctl configure --repository "$TEST_DIR/repository" --mountpoint none >/dev/null
pass 'missing external mount prevents both init and backup without fallback writes'
mkdir "$TEST_DIR/unknown-directory"
printf 'keep me\n' > "$TEST_DIR/unknown-directory/sentinel"
ctl configure --repository "$TEST_DIR/unknown-directory" >/dev/null
expect_rc 65 ctl init
[[ $(cat "$TEST_DIR/unknown-directory/sentinel") == 'keep me' ]]
ctl configure --repository "$TEST_DIR/repository" >/dev/null
pass 'init refuses a nonempty unknown directory and preserves its contents'

if (( EUID != 0 )); then
    printf 'unreadable synthetic data\n' > "$TEST_DIR/source two/unreadable.txt"
    chmod 000 "$TEST_DIR/source two/unreadable.txt"
    expect_rc 3 ctl backup --json
    jq -e 'select(.message_type=="summary")' "$TEST_DIR/last.stdout" >/dev/null
    ctl logs --lines 1 --json | jq -e 'select(.action=="backup" and .result=="incomplete" and .exit_code==3)' >/dev/null
    chmod 600 "$TEST_DIR/source two/unreadable.txt"
    pass 'real unreadable file yields exit 3, incomplete snapshot and incomplete audit event'
else printf '# SKIP unreadable-file test when running as root\n'; fi
ctl backup >/dev/null
before=$(count_snapshots)
ctl configure --keep-last 1 --keep-daily 0 --keep-weekly 0 --keep-monthly 0 >/dev/null
ctl retention --dry-run > "$TEST_DIR/retention-preview"
[[ $(count_snapshots) == "$before" ]]
ctl retention --json > "$TEST_DIR/retention-preview.json"
jq -e . "$TEST_DIR/retention-preview.json" >/dev/null
[[ $(count_snapshots) == "$before" ]]
pass 'explicit and default retention dry-run leave all snapshots intact'
ctl retention --apply > "$TEST_DIR/retention-applied"
[[ $(count_snapshots) == 1 ]]
pass 'explicit retention apply forgets/prunes only synthetic temporary repository'
ctl check > "$TEST_DIR/check.out"
ctl check --read-data > "$TEST_DIR/check-data.out"
ctl check --json | jq -e '.message_type=="summary" and .num_errors==0' >/dev/null
ctl stats --json > "$TEST_DIR/stats.json"
jq -e '.unit=="bytes" and .mode=="restore-size" and .repository_allocated_bytes>0 and .restic.total_size>0' "$TEST_DIR/stats.json" >/dev/null
ctl stats --mode raw-data --json | jq -e '.mode=="raw-data" and .restic.total_size>0' >/dev/null
pass 'metadata and full-data checks pass; stats separate logical/unique blob bytes from filesystem allocation'
ctl logs --json --lines 99999 > "$TEST_DIR/events.jsonl"
jq -e . "$TEST_DIR/events.jsonl" >/dev/null
if grep -q 'synthetic-test-password\|wrong-synthetic-password' "$TEST_DIR/events.jsonl"; then exit 1; fi
XDG_STATE_HOME="$TEST_DIR/empty-state" ctl logs --json > "$TEST_DIR/empty-logs.jsonl"
[[ ! -s $TEST_DIR/empty-logs.jsonl ]]
pass 'audit JSON contains results/exit codes without test passwords'
# Rotation is exercised with a large, synthetic event in this test's own log.
jq -cn '{timestamp:"test",action:"test",phase:"end",result:"success",exit_code:0,duration_seconds:0,detail:("x"*1048600)}' > "$XDG_STATE_HOME/backupctl/events.jsonl"
ctl check >/dev/null
[[ -f $XDG_STATE_HOME/backupctl/events.jsonl.1 ]]
(( $(stat -c %s "$XDG_STATE_HOME/backupctl/events.jsonl") < 1048576 ))
jq -e . "$XDG_STATE_HOME/backupctl/events.jsonl.1" >/dev/null
pass 'audit rotates at the configured size without corrupting JSON'

if command -v systemd-analyze >/dev/null; then
    ctl schedule render --output "$TEST_DIR/units with spaces" --calendar '*-*-* 02:00:00' > "$TEST_DIR/systemd.out"
    unit_hash=$(sha256sum < "$TEST_DIR/units with spaces/backupctl.timer")
    expect_rc 65 ctl schedule render --output "$TEST_DIR/units with spaces" --calendar 'definitely not a calendar'
    [[ $unit_hash == "$(sha256sum < "$TEST_DIR/units with spaces/backupctl.timer")" ]]
    if grep -Eq 'retention|--apply' "$TEST_DIR/units with spaces/backupctl.service"; then exit 1; fi
    pass 'offline systemd verification succeeds; invalid calendar preserves timer; default service only backs up'
    printf '# Timer activation/execution deliberately NOT tested or enabled\n'
fi
printf '# PASS: %s integration groups\n' "$passed"
