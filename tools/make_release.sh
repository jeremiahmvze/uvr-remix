#!/bin/zsh
# Build dist/UVR-Remix-<version>.zip and .dmg from dist/build/UVR Remix.app (run tools/package_app.sh first).
# Works on a staged copy: caches are removed, the build machine's Python prefixes are replaced inside the
# bundled Python (text and binaries, same length, changed Mach-O files re-signed), and the result must not
# contain the build user's name or other personal strings. Models and user data are never included: the app
# keeps them in ~/Library/Application Support/UVR Remix and downloads models on demand.
set -euo pipefail; setopt null_glob
FORK="${0:A:h:h}"
APP="$FORK/dist/build/UVR Remix.app"
[ -d "$APP" ] || { echo "Run tools/package_app.sh first ($APP is missing)"; exit 1; }
V=$(defaults read "$APP/Contents/Info.plist" CFBundleShortVersionString)
BP="$APP/Contents/Resources/python/bin/python3.11"
ST=$(mktemp -d); trap 'rm -rf "$ST"' EXIT
mkdir "$ST/dmg"; S="$ST/dmg/UVR Remix.app"

ditto "$APP" "$S"
R="$S/Contents/Resources"
rm -rf "$R/python/.deps-stamp" "$R/app/dist"
find "$S" -name __pycache__ -prune -exec rm -rf {} +

# Scrub the prefixes baked in when the bundle was built: the uv Python install the copy came from (sysconfig,
# libpython's install name) and the build path pip wrote into script shebangs.
UVP=$(uv python find --managed-python 3.11); UVP="${UVP:A:h:h}"
"$BP" - "$R/python" "$UVP" "$UVP:A" "${APP:A}/Contents/Resources/python" "$APP/Contents/Resources/python" <<'PY'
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

leaks() { grep -rl --binary-files=binary -i -E "jeremiahmaze|coolers|fmfromb|Plugin Development" "$1" || true; }
L=$(leaks "$S"); [ -z "$L" ] || { echo "LEAK in the staged app:"; echo "$L"; exit 1; }
echo "Leak scan clean: staged app."

mkdir -p "$FORK/dist"; Z="$FORK/dist/UVR-Remix-$V.zip"; D="$FORK/dist/UVR-Remix-$V.dmg"; rm -f "$Z" "$D"
ditto -c -k --keepParent "$S" "$Z"
mkdir "$ST/unzip"; ditto -x -k "$Z" "$ST/unzip"
L=$(leaks "$ST/unzip"); [ -z "$L" ] || { echo "LEAK in the zip:"; echo "$L"; rm -f "$Z"; exit 1; }
echo "Leak scan clean: unpacked zip."
ln -s /Applications "$ST/dmg/Applications"
hdiutil create -quiet -volname "UVR Remix" -srcfolder "$ST/dmg" -format ULMO "$D"
echo "Built $Z ($(du -h "$Z" | cut -f1)) and $D ($(du -h "$D" | cut -f1))"
