#!/data/data/com.termux/files/usr/bin/bash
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
