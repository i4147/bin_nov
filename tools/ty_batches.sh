#!#!/data/data/com.termux/files/usr/bin/sh
# Run ty over the root-level scripts one batch at a time and print a summary.
#
#   tools/ty_batches.sh [BATCHDIR] [TY]
#
# BATCHDIR defaults to /tmp/tywork and must already hold batch_00, batch_01, ...
# (create them with tools/make_batches.py). TY defaults to the ty in the
# environment set up by tools/setup_ty_env.sh.
#
# Each batch prints its diagnostic count; the exit status is non-zero if any
# batch reported anything.
set -uo pipefail
PREFIX="#!/data/data/com.termux/files/usr"

BATCHDIR="#!/data/data/com.termux/files/usr/tmp/tywork"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TY="ty"
PYTHON="python"

if [[ ! -d "${BATCHDIR}" ]]; then
    echo "error: ${BATCHDIR} does not exist; run tools/make_batches.py first" >&2
    exit 2
fi

shopt -s nullglob
batches=("${BATCHDIR}"/batch_*)
shopt -u nullglob
if [[ ${#batches[@]} -eq 0 ]]; then
    echo "error: no batch_* files in ${BATCHDIR}; run tools/make_batches.py first" >&2
    exit 2
fi

cd "${REPO_ROOT}" || exit 2

status=0
for batch in "${batches[@]}"; do
    mapfile -t files < "${batch}"
    if [[ ${#files[@]} -eq 0 ]]; then
        continue
    fi
    # shellcheck disable=SC2016
    summary="$("${TY}" check --python "${PYTHON}" --output-format concise "${files[@]}" 2>&1 | tail -1)"
    printf '%-14s %s\n' "$(basename "${batch}")" "${summary}"
    if [[ "${summary}" != "All checks passed!" ]]; then
        status=1
    fi
done

if [[ ${status} -eq 0 ]]; then
    echo
    echo "all batches clean"
else
    echo
    echo "some batches reported diagnostics" >&2
fi
exit "${status}"
