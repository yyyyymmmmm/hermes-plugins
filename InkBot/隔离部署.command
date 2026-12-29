#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
payload='/Applications/Hermes Agent.app/Contents/Resources/agent-payload'
[[ -x "$payload/venv/bin/python" && -x "$payload/bin/hermes" ]] || { echo '请先安装 Hermes Agent。'; exit 1; }
base="$HOME/Library/Application Support/InkBot Preview"
mkdir -p "$base"
exec /usr/bin/env -i HOME="$base" HERMES_HOME="$base/.hermes" PATH="$payload/bin:/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin" LANG=en_US.UTF-8 TMPDIR="${TMPDIR:-$base}" HERMES_DISABLE_LAZY_INSTALLS=1 "$payload/venv/bin/python" -B preview_install.py
