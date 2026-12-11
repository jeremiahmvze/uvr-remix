#!/bin/zsh
# Build or update the self-contained /Applications/UVR Remix.app from this fork.
#   Contents/Resources/python  - the Python env (copied once from .venv)
#   Contents/Resources/app     - code + your settings (the app's working folder)
#   ~/Library/Application Support/UVR Remix/models - downloaded models, kept outside the app (index seeded at launch)
# Re-running only refreshes code. Settings (data.pkl), presets, prefs and caches already inside the app
# are never overwritten, and downloaded models are never copied into the app. Run: tools/package_app.sh
set -euo pipefail
FORK="${0:A:h:h}"
APP="/Applications/UVR Remix.app"
C="$APP/Contents"; R="$C/Resources"

mkdir -p "$C/MacOS" "$R/app"

# Python: copy once (ditto keeps symlinks, permissions and signatures). The conda env is relocatable.
if [ ! -x "$R/python/bin/python3.10" ]; then
  echo "Copying Python environment..."
  ditto "$(readlink -f "$FORK/.venv")" "$R/python"
fi

# Code: refresh every run. Excluded paths are user data (or dev-only) and are left untouched in the app.
echo "Syncing code..."
rsync -a --delete \
  --exclude .git --exclude .gitignore --exclude .venv --exclude '__pycache__' --exclude '*.command' \
  --exclude docs --exclude tools --exclude dist --exclude models --exclude data.pkl --exclude 'data.pkl.*' \
  --exclude ensemble_temps --exclude temp_sample_clips \
  --exclude gui_data/saved_settings --exclude gui_data/saved_ensembles \
  --exclude gui_data/web_prefs.json --exclude gui_data/web_cache \
  "$FORK/" "$R/app/"

# User data: seed from the fork the first time only.
seed() { [ -e "$R/app/$1" ] || { [ -e "$FORK/$1" ] && ditto "$FORK/$1" "$R/app/$1" && echo "Seeded $1"; } || true; }
for p in data.pkl gui_data/saved_settings gui_data/saved_ensembles gui_data/web_prefs.json gui_data/web_cache; do seed "$p"; done
# Models: the app ships only the small index files (model_data, configs). The launcher copies them to
# Application Support, where downloaded models also go, without overwriting anything there.
rm -rf "$R/app/models"
(cd "$FORK/models" && git ls-files . | while read -r f; do [ -e "$f" ] && echo "$f"; done) | rsync -a --files-from=- "$FORK/models/" "$R/app/models/"
mkdir -p "$R/app/ensemble_temps" "$R/app/temp_sample_clips"

cp "$FORK/gui_data/img/UVR-Remix.icns" "$R/"
cat > "$C/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>CFBundleName</key><string>UVR Remix</string>
 <key>CFBundleDisplayName</key><string>UVR Remix</string>
 <key>CFBundleIdentifier</key><string>local.uvr.fork</string>
 <key>CFBundleExecutable</key><string>UVR Remix</string>
 <key>CFBundleIconFile</key><string>UVR-Remix.icns</string>
 <key>CFBundlePackageType</key><string>APPL</string>
 <key>CFBundleShortVersionString</key><string>1.0.0</string>
 <key>LSMinimumSystemVersion</key><string>12.0</string>
 <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
cat > "$C/MacOS/UVR Remix" <<'EOF'
#!/bin/zsh
# Everything lives inside this app: run its own Python on its own copy of the code.
R="${0:A:h:h}/Resources"
export UVR_MODELS_DIR="$HOME/Library/Application Support/UVR Remix/models"
mkdir -p "$HOME/Library/Logs" "$UVR_MODELS_DIR" && rsync -a --ignore-existing "$R/app/models/" "$UVR_MODELS_DIR/"
export SSL_CERT_FILE="$R/python/ssl/cacert.pem"
cd "$R/app" && exec "$R/python/bin/python3.10" -W ignore uvr_web.py >> "$HOME/Library/Logs/UVR Remix.log" 2>&1
EOF
chmod +x "$C/MacOS/UVR Remix"
rm -f "$C/MacOS/UVR"   # launcher from the older, folder-pointing version
touch "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP"
"$R/python/bin/python3.10" -c "import torch, webview; print('App Python OK: torch', torch.__version__)"
echo "Built $APP ($(du -sh "$APP" | cut -f1))"
