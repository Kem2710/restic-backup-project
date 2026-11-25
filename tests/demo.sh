#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
TEST_DIR=$(mktemp -d /tmp/backupctl-demo-test.XXXXXX)
mkdir "$TEST_DIR/bin"
cp "$ROOT/tests/fixtures/systemctl" "$TEST_DIR/bin/systemctl"
chmod 755 "$TEST_DIR/bin/systemctl"
export PATH="$TEST_DIR/bin:$PATH" MOCK_SYSTEMD_CASE=disabled
trap 'printf "Demo test artifacts: %s\n" "$TEST_DIR"' EXIT
bash "$ROOT/scripts/demo.sh" > "$TEST_DIR/output" 2> "$TEST_DIR/error"
demo_dir=$(sed -n 's/^Demo workspace: //p' "$TEST_DIR/output")
report="$demo_dir/DEMO-REPORT.md"
[[ -f $report && -f $demo_dir/expected-v1.sha256 && -f $demo_dir/expected-v2.sha256 ]]
grep -Fq 'Kết quả: **PASS**' "$report"
grep -Fq 'SHA-256 kỳ vọng' "$report"
grep -Fq 'SHA-256 khôi phục' "$report"
grep -Fq 'overdue' "$report"
[[ -f $demo_dir/restore\ old$demo_dir/data/deleted.txt && ! -e $demo_dir/restore\ latest$demo_dir/data/deleted.txt ]]
printf 'ok demo 01 - real two-version recovery and Vietnamese Markdown report with expected/restored hashes\n'
cat > "$TEST_DIR/restic-fails" <<'MOCK'
#!/usr/bin/env bash
if [[ $1 == version ]]; then printf 'restic 0.18.1 compiled with synthetic-test\n'; exit 0; fi
printf 'Synthetic init failure\n' >&2
exit 42
MOCK
chmod 755 "$TEST_DIR/restic-fails"
rc=0
BACKUPCTL_RESTIC="$TEST_DIR/restic-fails" bash "$ROOT/scripts/demo.sh" > "$TEST_DIR/failed-output" 2> "$TEST_DIR/failed-error" || rc=$?
[[ $rc == 42 ]]
failed_dir=$(sed -n 's/^Demo workspace: //p' "$TEST_DIR/failed-output")
grep -Fq 'Kết quả: **FAIL**' "$failed_dir/DEMO-REPORT.md"
if grep -Fq 'Kết quả: **PASS**' "$failed_dir/DEMO-REPORT.md"; then exit 1; fi
printf 'ok demo 02 - injected init error produces FAIL report and preserves exit 42\n'
printf '# PASS: 2 demo groups; timer behavior mocked, repository/recovery in success run uses real Restic\n'
