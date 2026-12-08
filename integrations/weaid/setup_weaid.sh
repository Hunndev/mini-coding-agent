#!/usr/bin/env bash
# Set up WEBIG.AI (WeAid voice assistant) next to this repo, running fully
# local on Qwen4-35B-A3B via Ollama, with mini-coding-agent as its coding tool.
#
#   integrations/weaid/setup_weaid.sh            # default: ~/Desktop/WEBIG.AI
#   WEAID_DIR=/path/to/WEBIG.AI integrations/weaid/setup_weaid.sh
#
# WEBIG.AI is a modified version of Mark-LVIII by FatihMakes, licensed
# CC BY-NC 4.0 (non-commercial only). It is cloned from the original source
# into its own folder, renamed by rebrand.py, and is not part of this repository.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WEAID_DIR="${WEAID_DIR:-$HOME/Desktop/WEBIG.AI}"
WEAID_REPO="${WEAID_REPO:-https://github.com/FatihMakes/Mark-LVIII.git}"
# The patch scripts depend on this exact source; a newer one may not match.
WEAID_COMMIT="${WEAID_COMMIT:-87ae1c6}"
MODEL="${QWEN_MODEL:-qwen4:35b-a3b}"
PYTHON="${WEAID_PYTHON:-}"
VOICE="${WEAID_VOICE:-Yuna}"          # macOS voice for spoken answers
STT_MODEL="${WEAID_STT_MODEL:-small}" # faster-whisper size

echo "==> WEBIG.AI: $WEAID_DIR"
echo "    (based on Mark-LVIII by FatihMakes, CC BY-NC 4.0 — non-commercial use only)"
if [ ! -d "$WEAID_DIR/.git" ]; then
  git clone "$WEAID_REPO" "$WEAID_DIR"
  git -C "$WEAID_DIR" checkout -q "$WEAID_COMMIT"
fi

echo "==> Applying WEBIG.AI / WeAid names"
python3 "$REPO_ROOT/integrations/weaid/rebrand.py" "$WEAID_DIR"

echo "==> Applying the assistant constitution (constitution.py)"
python3 "$REPO_ROOT/integrations/weaid/apply_constitution.py" "$WEAID_DIR"

echo "==> Applying the microphone guard"
python3 "$REPO_ROOT/integrations/weaid/apply_mic_guard.py" "$WEAID_DIR"

# WEBIG.AI supports Python 3.11–3.13.
if [ -z "$PYTHON" ]; then
  for candidate in python3.11 python3.12 python3.13; do
    if command -v "$candidate" >/dev/null 2>&1; then PYTHON="$(command -v "$candidate")"; break; fi
  done
fi
[ -n "$PYTHON" ] || { echo "Need Python 3.11–3.13 (brew install python@3.11)" >&2; exit 1; }

if [ ! -x "$WEAID_DIR/.venv/bin/python" ]; then
  echo "==> Creating venv with $PYTHON and installing requirements (a few minutes)"
  "$PYTHON" -m venv "$WEAID_DIR/.venv"
  "$WEAID_DIR/.venv/bin/pip" install -q --upgrade pip
  "$WEAID_DIR/.venv/bin/pip" install -q -r "$WEAID_DIR/requirements.txt" faster-whisper
fi

echo "==> Linking the mini-coding-agent plugin"
ln -sf "$REPO_ROOT/integrations/weaid/coding_agent_bridge.py" "$WEAID_DIR/plugins/coding_agent_bridge.py"

echo "==> Checking Ollama and $MODEL"
if ! curl -sf -m 3 http://127.0.0.1:11434/api/version >/dev/null; then
  brew services start ollama >/dev/null
  for _ in $(seq 1 20); do curl -sf -m 2 http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
fi
ollama list | awk '{print $1}' | grep -qx "$MODEL" || ollama pull "$MODEL"

echo "==> Writing WeAid settings: local pipeline (Whisper -> $MODEL -> macOS voice)"
cd "$WEAID_DIR"
"$WEAID_DIR/.venv/bin/python" "$REPO_ROOT/integrations/weaid/configure_local.py" \
  --model "$MODEL" --voice "$VOICE" --stt-model "$STT_MODEL"

echo
echo "Done. Start WeAid with:  $REPO_ROOT/integrations/weaid/run_weaid.sh"
