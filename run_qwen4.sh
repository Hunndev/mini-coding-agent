#!/usr/bin/env bash
# Run mini-coding-agent against a local Qwen4-35B-A3B served by Ollama.
#   ./run_qwen4.sh                    # interactive REPL
#   ./run_qwen4.sh "README 요약해줘"   # one-shot prompt
#   ./run_qwen4.sh --approval auto    # any mini_coding_agent.py flag works
#   ./run_qwen4.sh voice              # voice mode (Enter to talk, Korean)
#   ./run_qwen4.sh voice --hands-free # always listening
set -euo pipefail
MODEL="${QWEN_MODEL:-qwen4:35b-a3b}"
HOST="${OLLAMA_HOST_URL:-http://127.0.0.1:11434}"
cd "$(dirname "$0")"

if ! curl -sf -m 3 "$HOST/api/version" >/dev/null; then
  echo "Ollama is not running at $HOST — starting it (brew services start ollama)..." >&2
  brew services start ollama >/dev/null
  for _ in $(seq 1 20); do curl -sf -m 2 "$HOST/api/version" >/dev/null && break; sleep 1; done
fi
if ! ollama list | awk '{print $1}' | grep -qx "$MODEL"; then
  echo "Pulling $MODEL (~37 GB, first run only)..." >&2
  ollama pull "$MODEL"
fi

PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python
SCRIPT=mini_coding_agent.py
if [ "${1:-}" = "voice" ]; then
  shift
  SCRIPT=voice_agent.py
fi
exec "$PY" "$SCRIPT" --provider ollama --model "$MODEL" --host "$HOST" "$@"
