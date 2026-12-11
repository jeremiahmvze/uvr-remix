#!/bin/zsh
# Build the self-contained, relocatable dist/build/UVR Remix.app (v2, Apple Silicon) from this repo.
#   Contents/Resources/python - uv python-build-standalone cpython 3.11 + pinned deps (tools/bundle-requirements.txt)
#   Contents/Resources/app    - the code (uvr6, remix, gui_web, uvr_web.py ...); holds no user data
#   Contents/Resources/bin    - ffmpeg and rubberband (+ ../lib dylibs), put first on PATH by the launcher
# User data, settings and downloaded models live in ~/Library/Application Support/UVR Remix, never in the app.
# Re-running refreshes code and re-installs deps only when the requirements file changed. Run: tools/package_app.sh
set -euo pipefail
FORK="${0:A:h:h}"
APP="$FORK/dist/build/UVR Remix.app"
C="$APP/Contents"; R="$C/Resources"
REQ="$FORK/tools/bundle-requirements.txt"
VENV_PY="${UVR6_VENV:-$HOME/.uvr6-venv}/bin/python"   # dev env: only used to locate ffmpeg/libsndfile

mkdir -p "$C/MacOS" "$R/app" "$R/bin" "$R/lib"

# Python: copy once from the uv standalone build (ditto keeps symlinks and signatures).
if [ ! -x "$R/python/bin/python3.11" ]; then
  echo "Copying standalone Python 3.11..."
  uv python install 3.11 >/dev/null
  SRC=$(uv python find --managed-python 3.11)
  ditto "${SRC:A:h:h}" "$R/python"
  rm -f "$R/python/.deps-stamp"
fi
BP="$R/python/bin/python3.11"
STAMP=$(md5 -q "$REQ")
if [ "$(cat "$R/python/.deps-stamp" 2>/dev/null)" != "$STAMP" ]; then
  echo "Installing dependencies..."
  uv pip install --python "$BP" --break-system-packages -r "$REQ"
  echo "$STAMP" > "$R/python/.deps-stamp"
fi

# Code: refresh every run.
echo "Syncing code..."
rsync -a --delete \
  --exclude .git --exclude .gitignore --exclude '__pycache__' --exclude '*.command' --exclude '*.egg-info' \
  --exclude /docs --exclude /tools --exclude /dist --exclude /requirements --exclude /tests --exclude /.venv \
  "$FORK/" "$R/app/"

# Binaries: ffmpeg (static arm64, from imageio-ffmpeg) and rubberband with its dylibs relinked to the bundle.
cp -f "$("$VENV_PY" -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')" "$R/bin/ffmpeg"
RB=$(readlink -f /opt/homebrew/bin/rubberband)
SF=$("$VENV_PY" -c 'import _soundfile_data,os;print(os.path.join(os.path.dirname(_soundfile_data.__file__),"libsndfile_arm64.dylib"))')
cp -f "$RB" "$R/bin/rubberband"
cp -f "$(readlink -f /opt/homebrew/opt/libsamplerate/lib/libsamplerate.0.dylib)" "$R/lib/libsamplerate.0.dylib"
cp -f "$SF" "$R/lib/libsndfile.1.dylib"
chmod u+w "$R/bin/"* "$R/lib/"*
install_name_tool -id @loader_path/libsamplerate.0.dylib "$R/lib/libsamplerate.0.dylib"
install_name_tool -id @loader_path/libsndfile.1.dylib "$R/lib/libsndfile.1.dylib"
install_name_tool -change /opt/homebrew/opt/libsamplerate/lib/libsamplerate.0.dylib @executable_path/../lib/libsamplerate.0.dylib "$R/bin/rubberband"
install_name_tool -change /opt/homebrew/opt/libsndfile/lib/libsndfile.1.dylib @executable_path/../lib/libsndfile.1.dylib "$R/bin/rubberband"
for f in "$R/lib/"* "$R/bin/rubberband"; do codesign -f -s - "$f" 2>/dev/null; done
if otool -L "$R/bin/rubberband" "$R/lib/"* | grep -q /opt/homebrew; then echo "rubberband still links /opt/homebrew"; exit 1; fi

cp "$FORK/remix/data/UVR-Remix.icns" "$R/"
cat > "$C/Info.plist" <<'PL'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>CFBundleName</key><string>UVR Remix</string>
 <key>CFBundleDisplayName</key><string>UVR Remix</string>
 <key>CFBundleIdentifier</key><string>local.uvr.fork</string>
 <key>CFBundleExecutable</key><string>UVR Remix</string>
 <key>CFBundleIconFile</key><string>UVR-Remix.icns</string>
 <key>CFBundlePackageType</key><string>APPL</string>
 <key>CFBundleShortVersionString</key><string>2.0.0</string>
 <key>LSMinimumSystemVersion</key><string>13.0</string>
 <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PL
cat > "$C/MacOS/UVR Remix" <<'EOF2'
#!/bin/zsh
# Everything lives inside this app: its own Python, binaries and code. User data goes to Application Support.
R="${0:A:h:h}/Resources"
export PATH="$R/bin:$PATH"
export PYTORCH_ENABLE_MPS_FALLBACK=1
export SSL_CERT_FILE="$("$R/python/bin/python3.11" -c 'import certifi;print(certifi.where())')"
mkdir -p "$HOME/Library/Logs"
cd "$R/app" && exec "$R/python/bin/python3.11" -W ignore uvr_web.py >> "$HOME/Library/Logs/UVR Remix.log" 2>&1
EOF2
chmod +x "$C/MacOS/UVR Remix"
touch "$APP"
"$BP" -c "import torch, webview; print('App Python OK: torch', torch.__version__)"
echo "Built $APP ($(du -sh "$APP" | cut -f1))"
