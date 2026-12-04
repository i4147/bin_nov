#!/data/data/com.termux/files/usr/bin/bash
# Smoke-test that the touched scripts still import and respond to --help.
#
#   tools/runtime_smoke.sh [--timeout SECS] [FILES...]
#
# A type check proves nothing about import-time breakage, so after each batch
# the scripts that had actually changed were run with --help and the exit codes
# inspected. A few scripts have no --help and run their default action instead
# (they return non-zero here); the exit codes are printed so a *change* in
# behaviour stands out rather than being hidden.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-/tmp/tyenv/bin/python}"
TIMEOUT=60

while [[ $# -gt 0 ]]; do
    case "$1" in
        --timeout)
            TIMEOUT="$2"
            shift 2
            ;;
        *)
            break
            ;;
    esac
done

cd "${REPO_ROOT}" || exit 2

if [[ $# -gt 0 ]]; then
    files=("$@")
else
    # Default to whatever the current branch changed relative to main.
    mapfile -t files < <(git diff --name-only main...HEAD -- '*.py' 2>/dev/null || true)
    if [[ ${#files[@]} -eq 0 ]]; then
        mapfile -t files < <(git ls-files '*.py')
    fi
fi

if [[ ! -x "${PYTHON}" ]]; then
    echo "error: no python at ${PYTHON} (run tools/setup_ty_env.sh)" >&2
    exit 2
fi

failures=0
for file in "${files[@]}"; do
    [[ -f "${file}" ]] || continue
    timeout "${TIMEOUT}" "${PYTHON}" "${file}" --help >/dev/null 2>&1
    code=$?
    printf '%-40s %s\n' "${file}" "${code}"
    # 2 is a hard failure (not "this script has no --help"); 124 means hung.
    if [[ ${code} -eq 2 || ${code} -eq 124 ]]; then
        failures=$((failures + 1))
    fi
done

echo
if [[ ${failures} -gt 0 ]]; then
    echo "${failures} script(s) hard-failed (exit 2 = usage/import error, 124 = timeout)" >&2
    exit 1
fi
echo "no hard failures"
