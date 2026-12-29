#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -x "${SCRIPT_DIR}/TranslateKing" ]]; then
  exec "${SCRIPT_DIR}/TranslateKing" "$@"
elif [[ -x "${SCRIPT_DIR}/.venv/bin/python3" ]]; then
  exec "${SCRIPT_DIR}/.venv/bin/python3" "${SCRIPT_DIR}/src/translateking.pyw" "$@"
else
  exec python3 "${SCRIPT_DIR}/src/translateking.pyw" "$@"
fi
