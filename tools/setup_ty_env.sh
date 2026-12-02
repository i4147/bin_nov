#!/usr/bin/env bash
# Set up a throwaway environment for checking these scripts with ty.
#
#   tools/setup_ty_env.sh [VENV_DIR]
#
# Defaults to /tmp/tyenv. Installs ty plus the third-party packages the
# root-level scripts import, and installs the `dh` helper from its GitHub
# repository (NOT the older PyPI `dh-slim` release -- see README.md).
set -euo pipefail

VENV_DIR="${1:-/tmp/tyenv}"
# pip needs the git+ prefix for a VCS install.
DH_REPO="${DH_REPO:-git+https://github.com/i4147/dh.git}"

echo "==> creating venv at ${VENV_DIR}"
python3 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --quiet --upgrade pip

echo "==> installing ty and script dependencies"
"${VENV_DIR}/bin/pip" install --quiet \
    ty \
    loguru \
    libcst \
    brotli \
    brotlicffi \
    zstandard \
    lz4 \
    py7zr \
    rich

echo "==> installing dh from ${DH_REPO}"
"${VENV_DIR}/bin/pip" install --quiet --force-reinstall "${DH_REPO}"

echo
echo "==> versions"
"${VENV_DIR}/bin/ty" --version
"${VENV_DIR}/bin/python" - <<'PY'
import dh

# These exports are only in the repository version of dh; the PyPI
# dh-slim 1.4.8 release is missing contains_asian.
for name in ("contains_asian", "runcmd", "atomic_write", "mpf", "fsz", "SKIP_DIRS"):
    print(f"  dh.{name}: {'ok' if hasattr(dh, name) else 'MISSING'}")

import inspect

print("  runcmd returns:", inspect.signature(dh.runcmd).return_annotation)
PY

echo
echo "Environment ready. Run:"
echo "    ${VENV_DIR}/bin/ty check --python ${VENV_DIR} --output-format concise \$(ls *.py)"
