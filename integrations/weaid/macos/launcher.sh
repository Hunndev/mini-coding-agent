#!/bin/bash
# WeAid.app launcher (Contents/MacOS/WeAid).
#
# The app bundle is read-only and may run from a translocated path, so the
# source is copied to ~/Library/Application Support/WeAid on first run (and
# refreshed when the app version changes); settings and memory are written
# there. Python and every library ship inside the bundle.
set -u

CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
RES="$CONTENTS/Resources"
PY="$RES/python/bin/python3"
SUPPORT="$HOME/Library/Application Support/WeAid"
APPDIR="$SUPPORT/weaid"
MCA="$SUPPORT/mini-coding-agent"
LOG="$HOME/Library/Logs/WeAid.log"
MODEL="${WEAID_MODEL:-qwen4:35b-a3b}"
HOST="http://127.0.0.1:11434"

mkdir -p "$SUPPORT" "$(dirname "$LOG")"
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') WeAid $(cat "$RES/VERSION" 2>/dev/null)"

# Finder starts apps with a minimal PATH.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1
export PYTHONUNBUFFERED=1   # so ~/Library/Logs/WeAid.log is written as things happen

say_dialog() {  # message, buttons ("A","B"), returns the button pressed
  /usr/bin/osascript -e "button returned of (display dialog \"$1\" with title \"WeAid\" buttons {$2} default button 1 with icon note)" 2>/dev/null
}

# 1. Source into Application Support (code files only; user data is never
#    in the payload, so it is never overwritten).
if [ "$(cat "$SUPPORT/VERSION" 2>/dev/null)" != "$(cat "$RES/VERSION")" ]; then
  echo "installing payload into $SUPPORT"
  /usr/bin/rsync -a "$RES/payload/weaid/" "$APPDIR/"
  /usr/bin/rsync -a --delete "$RES/payload/mini-coding-agent/" "$MCA/"
  cp "$RES/VERSION" "$SUPPORT/VERSION"
fi

# 2. Ollama: installed and running.
OLLAMA="$(command -v ollama || true)"
[ -z "$OLLAMA" ] && [ -x /Applications/Ollama.app/Contents/Resources/ollama ] && OLLAMA=/Applications/Ollama.app/Contents/Resources/ollama
if [ -z "$OLLAMA" ]; then
  if [ "$(say_dialog "WeAid는 로컬 AI 실행을 위해 Ollama가 필요합니다.\n\nOllama를 설치한 뒤 WeAid를 다시 실행해 주세요." '"다운로드 페이지 열기", "닫기"')" = "다운로드 페이지 열기" ]; then
    open "https://ollama.com/download"
  fi
  exit 0
fi
if ! curl -sf -m 3 "$HOST/api/version" >/dev/null; then
  echo "starting ollama"
  if [ -d /Applications/Ollama.app ]; then open -g -a Ollama; else nohup "$OLLAMA" serve >/dev/null 2>&1 & fi
  for _ in $(seq 1 30); do curl -sf -m 2 "$HOST/api/version" >/dev/null && break; sleep 1; done
fi
if ! curl -sf -m 3 "$HOST/api/version" >/dev/null; then
  say_dialog "Ollama 서버를 시작하지 못했습니다.\n\n터미널에서 'ollama serve'를 실행한 뒤 다시 시도해 주세요." '"닫기"' >/dev/null
  exit 1
fi

# 3. The model.
if ! curl -sf -m 5 "$HOST/api/tags" | grep -q "\"name\":\"$MODEL\""; then
  if [ "$(say_dialog "처음 실행입니다. AI 모델($MODEL, 약 35GB)을 내려받아야 합니다.\n\n터미널 창에서 다운로드가 진행됩니다. 완료되면 WeAid를 다시 실행해 주세요." '"다운로드", "닫기"')" = "다운로드" ]; then
    /usr/bin/osascript -e "tell application \"Terminal\" to activate" \
      -e "tell application \"Terminal\" to do script \"'$OLLAMA' pull $MODEL && echo && echo '완료되었습니다. WeAid를 다시 실행해 주세요.'\""
  fi
  exit 0
fi

# 4. First run: local engine settings (later changes in the app are kept).
if [ ! -f "$APPDIR/config/api_keys.json" ]; then
  echo "writing first-run settings"
  (cd "$APPDIR" && "$PY" "$MCA/integrations/weaid/configure_local.py" --model "$MODEL")
fi

# 5. Run.
export MINI_CODING_AGENT_HOME="$MCA"
export MINI_CODING_AGENT_WORKSPACE="${MINI_CODING_AGENT_WORKSPACE:-$HOME/Documents/WeAid Workspace}"
export MINI_CODING_AGENT_MODEL="$MODEL"
mkdir -p "$MINI_CODING_AGENT_WORKSPACE"
cd "$APPDIR"
exec "$PY" main.py
