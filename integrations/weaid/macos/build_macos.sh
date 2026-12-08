#!/usr/bin/env bash
# Build WeAid.app and WeAid-<version>-arm64.dmg (Apple Silicon, unsigned).
#
#   integrations/weaid/macos/build_macos.sh
#
# Self-contained: Python and every library are inside the app. The Qwen4 model
# is not; the app asks Ollama for it on first run.
#
# Steps: clone Mark-LVIII at a pinned commit -> rename to WEBIG.AI / WeAid ->
# apply the constitution -> add the mini-coding-agent plugin -> bundle a
# standalone Python with all requirements -> ad-hoc sign -> DMG.
#
# Signing: ad-hoc only. Recipients must right-click -> Open the first time.
# Set CODESIGN_ID="Developer ID Application: ..." to sign with a real identity
# (notarization is a separate step, not done here).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
HERE="$REPO_ROOT/integrations/weaid"
VERSION="${WEAID_VERSION:-1.0.0}"
UPSTREAM_REPO="${WEAID_REPO:-https://github.com/FatihMakes/Mark-LVIII.git}"
UPSTREAM_COMMIT="${WEAID_COMMIT:-87ae1c6}"
PY_RELEASE="${PY_RELEASE:-20261201}"
PY_VERSION="${PY_VERSION:-3.11.18}"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PY_RELEASE/cpython-$PY_VERSION+$PY_RELEASE-aarch64-apple-darwin-install_only.tar.gz"
CODESIGN_ID="${CODESIGN_ID:--}"

BUILD="$REPO_ROOT/build/weaid-macos"
DIST="$REPO_ROOT/dist"
APP="$BUILD/WeAid.app"
RES="$APP/Contents/Resources"
DMG="$DIST/WeAid-$VERSION-arm64.dmg"

[ "$(uname -m)" = "arm64" ] || { echo "Build on an Apple Silicon Mac." >&2; exit 1; }
mkdir -p "$BUILD" "$DIST"
rm -rf "$APP" "$BUILD/src" "$BUILD/dmg"

echo "==> Source: Mark-LVIII @ $UPSTREAM_COMMIT"
git clone -q "$UPSTREAM_REPO" "$BUILD/src"
git -C "$BUILD/src" checkout -q "$UPSTREAM_COMMIT"
UPSTREAM_FULL="$(git -C "$BUILD/src" rev-parse HEAD)"

echo "==> Rename to WEBIG.AI / WeAid, apply constitution and microphone guard"
python3 "$HERE/rebrand.py" "$BUILD/src"
python3 "$HERE/apply_constitution.py" "$BUILD/src"
python3 "$HERE/apply_mic_guard.py" "$BUILD/src"

echo "==> App bundle"
mkdir -p "$APP/Contents/MacOS" "$RES/payload/weaid" "$RES/payload/mini-coding-agent/integrations/weaid"
BUILD_NO="$(date +%Y%m%d%H%M)"
sed -e "s/__VERSION__/$VERSION/" -e "s/__BUILD__/$BUILD_NO/" "$HERE/macos/Info.plist" > "$APP/Contents/Info.plist"
install -m 755 "$HERE/macos/launcher.sh" "$APP/Contents/MacOS/WeAid"
echo "$VERSION+$BUILD_NO" > "$RES/VERSION"

# WEBIG.AI source: tracked files only, so no settings, memory or caches ship.
git -C "$BUILD/src" ls-files -z | rsync -a --from0 --files-from=- "$BUILD/src/" "$RES/payload/weaid/"
cp "$BUILD/src/NOTICE-WEBIG.AI.md" "$RES/payload/weaid/"
# Real copies instead of the dev symlinks.
cp "$REPO_ROOT/constitution.py" "$RES/payload/weaid/core/weaid_constitution.py"
cp "$HERE/weaid_mic_guard.py" "$RES/payload/weaid/core/weaid_mic_guard.py"
cp "$HERE/coding_agent_bridge.py" "$RES/payload/weaid/plugins/coding_agent_bridge.py"

# mini-coding-agent (Apache-2.0).
for f in mini_coding_agent.py model_providers.py voice_io.py voice_agent.py constitution.py LICENSE; do
  cp "$REPO_ROOT/$f" "$RES/payload/mini-coding-agent/"
done
cp "$HERE/configure_local.py" "$HERE/coding_agent_bridge.py" "$RES/payload/mini-coding-agent/integrations/weaid/"

# Licenses, visible at the top of Resources.
cp "$BUILD/src/LICENSE" "$RES/LICENSE-WEBIG.AI-CC-BY-NC-4.0.txt"
cp "$BUILD/src/NOTICE-WEBIG.AI.md" "$RES/"
cp "$REPO_ROOT/LICENSE" "$RES/LICENSE-mini-coding-agent-Apache-2.0.txt"
echo "Built from $UPSTREAM_REPO @ $UPSTREAM_FULL" > "$RES/SOURCE.txt"

echo "==> Icon"
ICON="$BUILD/icon"; rm -rf "$ICON"; mkdir -p "$ICON/weaid.iconset"
sips -s format png "$BUILD/src/config/weaid.ico" --out "$ICON/base.png" >/dev/null
for z in 16 32 128 256 512; do
  sips -z $z $z "$ICON/base.png" --out "$ICON/weaid.iconset/icon_${z}x${z}.png" >/dev/null
  sips -z $((z*2)) $((z*2)) "$ICON/base.png" --out "$ICON/weaid.iconset/icon_${z}x${z}@2x.png" >/dev/null
done
iconutil -c icns "$ICON/weaid.iconset" -o "$RES/weaid.icns"

echo "==> Python $PY_VERSION (standalone)"
TARBALL="$BUILD/python-$PY_VERSION-$PY_RELEASE.tar.gz"
[ -f "$TARBALL" ] || curl -fL --retry 3 -o "$TARBALL" "$PY_URL"
tar -xzf "$TARBALL" -C "$RES"          # creates $RES/python
PY="$RES/python/bin/python3"

echo "==> Libraries (a few minutes)"
"$PY" -m pip install -q --no-warn-script-location --upgrade pip
"$PY" -m pip install -q --no-warn-script-location -r "$BUILD/src/requirements.txt" faster-whisper
"$PY" -m pip freeze > "$RES/requirements.lock.txt"

echo "==> Trim"
find "$RES/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$RES/python/share/man" "$RES/python/lib/python3.11/test" "$RES/python/lib/python3.11/idlelib" \
       "$RES/python/lib/python3.11/site-packages/pip" "$RES/python/lib/python3.11/ensurepip"

echo "==> Check the bundled Python on its own"
(cd "$RES/payload/weaid" && env -i HOME="$HOME" PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 "$PY" -c "
import sys
assert sys.prefix.endswith('Resources/python'), sys.prefix
import PyQt6.QtWidgets, faster_whisper, sounddevice, cv2, httpx, numpy
import ui, main
print('    imports OK from', sys.prefix)")
find "$RES" -name "__pycache__" -type d -prune -exec rm -rf {} +

echo "==> Sign ($([ "$CODESIGN_ID" = "-" ] && echo ad-hoc || echo "$CODESIGN_ID"))"
codesign --force --deep --sign "$CODESIGN_ID" "$APP" 2>&1 | tail -2
codesign --verify "$APP" && echo "    signature OK"

echo "==> DMG"
mkdir -p "$BUILD/dmg"
mv "$APP" "$BUILD/dmg/WeAid.app"
ln -s /Applications "$BUILD/dmg/Applications"
cat > "$BUILD/dmg/처음 실행 안내 (READ ME).txt" <<EOF
WeAid $VERSION (Apple Silicon)

설치
  1. WeAid를 Applications 폴더로 끌어다 놓습니다.
  2. 처음 열 때는 Applications에서 WeAid를 우클릭 → "열기"를 선택합니다.
     (서명되지 않은 앱이라 더블클릭하면 macOS가 막습니다. 막혔다면
      시스템 설정 → 개인정보 보호 및 보안 → "확인 없이 열기"를 누릅니다.)
  3. Ollama가 필요합니다: https://ollama.com/download
  4. 처음 실행하면 AI 모델(qwen4:35b-a3b, 약 35GB)을 내려받습니다.
     메모리 48GB 이상의 Apple Silicon Mac을 권장합니다.
  5. 마이크 권한을 물으면 허용합니다.

사용
  - "멈춰", "스탑", "stop"이라고 말하거나 입력하면 즉시 멈춥니다.
  - 코딩 요청은 문서 폴더의 "WeAid Workspace" 안에서 처리됩니다.
  - 설정과 기록: ~/Library/Application Support/WeAid
  - 로그: ~/Library/Logs/WeAid.log

라이선스
  WEBIG.AI는 FatihMakes의 Mark-LVIII를 수정한 버전이며 CC BY-NC 4.0
  (비상업적 이용만 허용) 라이선스를 따릅니다. 상업적 이용은 할 수 없습니다.
  mini-coding-agent는 Apache-2.0입니다.
  라이선스 전문은 WeAid.app/Contents/Resources 안에 있습니다.
EOF
rm -f "$DMG"
hdiutil create -quiet -volname "WeAid $VERSION" -srcfolder "$BUILD/dmg" -ov -format UDZO "$DMG"
mv "$BUILD/dmg/WeAid.app" "$APP"

echo
echo "App: $APP ($(du -sh "$APP" | cut -f1))"
echo "DMG: $DMG ($(du -h "$DMG" | cut -f1))"
shasum -a 256 "$DMG" | tee "$DMG.sha256"
