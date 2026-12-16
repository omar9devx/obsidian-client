#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"
# Keep a local startup log even if dependencies fail before the GUI opens.
data_root="${XDG_DATA_HOME:-${HOME}/.local/share}"
diag_dir="${data_root}/ObsidianClient/diagnostics"
mkdir -p "$diag_dir"
exec > >(tee "$diag_dir/startup.log") 2>&1
export PYTHONUNBUFFERED=1
if [ ! -f .venv/.obsidian-system-ready ]; then
  echo "[Obsidian] First run: installing system and Python dependencies. sudo may ask for your password."
  bash "$SCRIPT_DIR/install_linux.sh"
  mkdir -p "$SCRIPT_DIR/.venv"
  touch "$SCRIPT_DIR/.venv/.obsidian-system-ready"
fi
exec bash "$SCRIPT_DIR/run_linux.sh" "$@"
