#!/usr/bin/env bash
# Start WEBIG.AI (WeAid) on local Qwen4 with the mini-coding-agent plugin.
# Run integrations/weaid/setup_weaid.sh once first.
set -euo pipefail
WEAID_DIR="${WEAID_DIR:-$HOME/Desktop/WEBIG.AI}"
[ -x "$WEAID_DIR/.venv/bin/python" ] || { echo "Run integrations/weaid/setup_weaid.sh first." >&2; exit 1; }

if ! curl -sf -m 3 http://127.0.0.1:11434/api/version >/dev/null; then
  brew services start ollama >/dev/null
  for _ in $(seq 1 20); do curl -sf -m 2 http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
fi

cd "$WEAID_DIR"
exec .venv/bin/python main.py "$@"
