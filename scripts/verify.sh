#!/usr/bin/env bash
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
mapfile -t files < <(find . -type f -name '*.sh' -not -path './.git/*' -not -path '*/.venv/*' | sort)
files+=(tests/fixtures/systemctl)
for file in "${files[@]}"; do bash -n "$file"; done
printf 'bash -n: PASS (%s files)\n' "${#files[@]}"
if command -v shellcheck >/dev/null; then
    shellcheck -x "${files[@]}"
    printf 'ShellCheck: PASS\n'
else printf 'ShellCheck: SKIPPED (install with scripts/install-deps.sh)\n'; fi
bash tests/integration.sh
bash tests/status.sh
bash tests/demo.sh
