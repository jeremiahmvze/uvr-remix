#!/bin/zsh
# Build dist/UVR-Remix-<version>.zip and .dmg from /Applications/UVR Remix.app (run tools/package_app.sh first).
# Works on a staged copy: your settings, presets and caches are removed, the build machine's Python prefix is
# replaced inside the bundled Python (text and binaries, same length, changed binaries re-signed), and the
# result must not contain the build user's name. Models are never included: the app downloads them on demand.
set -euo pipefail; setopt null_glob
FORK="${0:A:h:h}"
APP="/Applications/UVR Remix.app"
V=$(defaults read "$APP/Contents/Info.plist" CFBundleShortVersionString)
ST=$(mktemp -d); trap 'rm -rf "$ST"' EXIT
mkdir "$ST/dmg"; S="$ST/dmg/UVR Remix.app"

ditto "$APP" "$S"
R="$S/Contents/Resources"; A="$R/app"
rm -rf "$A"/data.pkl* "$A/gui_data/web_prefs.json" "$A/gui_data/web_cache" "$R/python/conda-meta" "$A/dist" \
       "$A"/gui_data/saved_settings/*.json "$A"/gui_data/saved_ensembles/*.json "$A"/ensemble_temps/* "$A"/temp_sample_clips/*
find "$S" -name __pycache__ -prune -exec rm -rf {} +

# Starting settings: the build machine's defaults (WAV, subfolders...) with nothing chosen and no personal paths.
"$R/python/bin/python3.10" - "$APP/Contents/Resources/app/data.pkl" "$A/data.pkl" <<'PY'
import pickle, sys
d = pickle.load(open(sys.argv[1], 'rb'))
d.update(input_paths=(), export_path='', lastDir=None, chosen_process_method='',
         vr_model='Choose Model', mdx_net_model='Choose Model', demucs_model='Choose Model')
pickle.dump(d, open(sys.argv[2], 'wb'))
PY

# Scrub the Python prefix baked in when the env was built (shebangs, configs, compiled-in default paths).
# Both the env's real path and the .venv link that pip wrote into script headers.
"$R/python/bin/python3.10" - "$R/python" "$(readlink -f "$FORK/.venv")" "$FORK/.venv" <<'PY'
import os, subprocess, sys
root = sys.argv[1]
olds = sorted({a.encode() for a in sys.argv[2:]}, key=len, reverse=True)
for d, _, files in os.walk(root):
    for n in files:
        p = os.path.join(d, n)
        if os.path.islink(p): continue
        b = open(p, 'rb').read()
        if any(o in b for o in olds):
            for o in olds:  # same length keeps binaries valid; the extra slashes are harmless in a path
                b = b.replace(o, b'/opt/uvr-remix/python'.ljust(len(o), b'/'))
            open(p, 'wb').write(b)
            if b[:4] in (b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe'):  # Mach-O: edited bytes break the signature
                subprocess.run(['codesign', '-f', '-s', '-', p], check=True, capture_output=True)
PY

U=$(id -un)
if grep -rl --binary-files=binary "$U" "$S"; then echo "LEAK: '$U' found in the files above"; exit 1; fi
echo "Leak scan clean: no '$U' anywhere in the app."

mkdir -p "$FORK/dist"; Z="$FORK/dist/UVR-Remix-$V.zip"; D="$FORK/dist/UVR-Remix-$V.dmg"; rm -f "$Z" "$D"
ditto -c -k --keepParent "$S" "$Z"
ln -s /Applications "$ST/dmg/Applications"
hdiutil create -quiet -volname "UVR Remix" -srcfolder "$ST/dmg" -format ULMO "$D"
echo "Built $Z ($(du -h "$Z" | cut -f1)) and $D ($(du -h "$D" | cut -f1))"
