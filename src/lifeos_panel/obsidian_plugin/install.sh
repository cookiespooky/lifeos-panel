#!/usr/bin/env bash
# Standalone compatibility entry point; no core checkout is required.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "${LIFEOS_PANEL_PYTHON:-python3}" "$HERE/install.py" "$@"
