#!/usr/bin/env bash
# Summarise a ty run: total counts and a breakdown by diagnostic rule.
#
#   tools/ty_summary.sh [LOGFILE]
#
# With no LOGFILE, runs ty over every root-level script and summarises that.
# With a LOGFILE (saved --output-format concise output) it just reports on the
# saved text, which is handy for comparing a "before" and "after" run.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TY="${TY:-/tmp/tyenv/bin/ty}"
PYTHON="${PYTHON:-$(dirname "${TY}")/python}"

cd "${REPO_ROOT}" || exit 2

if [[ $# -ge 1 ]]; then
    log="$1"
    if [[ ! -f "${log}" ]]; then
        echo "error: no such file: ${log}" >&2
        exit 2
    fi
    echo "=== ${log}"
    input="${log}"
else
    input="$(mktemp)"
    trap 'rm -f "${input}"' EXIT
    echo "=== running ty over $(ls ./*.py | wc -l) root-level scripts"
    # shellcheck disable=SC2046
    "${TY}" check --python "${PYTHON}" --output-format concise ./*.py > "${input}" 2>&1
fi

echo "--- total"
tail -1 "${input}"

echo "--- errors / warnings"
printf 'errors:   %s\n' "$(grep -o 'error\[' "${input}" | wc -l | tr -d ' ')"
printf 'warnings: %s\n' "$(grep -o 'warning\[' "${input}" | wc -l | tr -d ' ')"

echo "--- by rule"
grep -o 'error\[[^]]*\]\|warning\[[^]]*\]' "${input}" 2>/dev/null | sort | uniq -c | sort -rn

echo "--- by file"
if grep -qE '^[^ ]+\.py:[0-9]+' "${input}"; then
    awk -F: '/^[^ ]+\.py:[0-9]+/ {print $1}' "${input}" | sort | uniq -c | sort -rn
else
    echo "(none)"
fi
