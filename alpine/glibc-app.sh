#!/bin/bash
# alpine/glibc-app.sh DEBIAN_ROOT BUILD: adds Debian's libraries in a folder of their
# own, and an unmodified Electron program, to the packed Alpine system in BUILD.
set -euo pipefail
debian=$(realpath "$1") build=$(realpath "$2")
export SOURCE_DATE_EPOCH=1798243200
squash=(-noappend -quiet -no-progress -comp zstd -Xcompression-level 19 -b 256K)
packed() { mksquashfs "$1" /tmp/part.img "${squash[@]}" > /dev/null; stat -c %s /tmp/part.img; }
s=https://snapshot.debian.org/archive/debian/20261226T000000Z
# What Electron's own Debian package asks for, and drawing with the graphics chip.
packages=base-files,libc6,libstdc++6,libgtk-3-0t64,libnotify4,libnss3,libxss1,libxtst6,xdg-utils,libatspi2.0-0t64,libuuid1,libsecret-1-0,libasound2t64,libgbm1,libcups2t64,libpulse0,fontconfig-config,xkb-data
extract() { mmdebstrap --mode=root --variant=extract --architectures=amd64 --keyring=/usr/share/keyrings/debian-archive-keyring.gpg --include="$1" \
  --dpkgopt='path-exclude=/usr/share/doc/*' --dpkgopt='path-exclude=/usr/share/man/*' --dpkgopt='path-exclude=/usr/share/locale/*' \
  trixie "$2" "deb [check-valid-until=no] $s trixie main" 2>&1 | tail -3; rm -rf "$2"/usr/share/{doc,man,locale} "$2"/var/{lib,cache}; }
extract "$packages,libgl1-mesa-dri,libegl1,libgles2" glibc
extract "$packages" glibc-no3d
echo "GLIBC Debian libraries for the app, with 3D: $(packed glibc) bytes packed, $(du -sb glibc | cut -f1) unpacked"
echo "GLIBC the same without 3D: $(packed glibc-no3d) bytes packed"
# How much of it the Debian image would need in addition.
cp -a glibc extra
(cd extra && find . \( -type f -o -type l \) | while read -r f; do [[ ! -e $debian/$f && ! -L $debian/$f ]] || rm -f "$f"; done; find . -type d -empty -delete)
echo "GLIBC what the Debian image lacks of it: $(packed extra) bytes packed"

api=https://api.github.com/repos/electron/electron/releases/latest
version=$(curl -sSf -H "Authorization: Bearer $GITHUB_TOKEN" "$api" | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"])')
base=https://github.com/electron/electron/releases/download/$version zip=electron-$version-linux-x64.zip
curl -sSfLO "$base/$zip"; curl -sSfLO "$base/SHASUMS256.txt"
grep -E "[ *]$zip\$" SHASUMS256.txt | sha256sum -c -
mkdir electron; python3 -m zipfile -e "$zip" electron; chmod -R a+rX electron; chmod +x electron/electron electron/chrome_crashpad_handler
echo "GLIBC Electron $version itself: $(packed electron) bytes packed"
mkdir electron/app
echo '{"name":"standin","version":"1.0.0","main":"main.js"}' > electron/app/package.json
cat > electron/app/main.js << 'JS'
const { app, BrowserWindow } = require('electron');
app.whenReady().then(() => {
  const window = new BrowserWindow({ frame: false });
  // The test page tries to leave, which a real app must refuse too.
  window.webContents.on('will-navigate', event => event.preventDefault());
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.loadURL('http://10.0.2.2:8000/?electron=' + process.versions.electron + '&glibc=' + process.report.getReport().header.glibcVersionRuntime);
});
JS
unsquashfs -q -no-progress -d system "$build/squashfs.img" > /dev/null
mkdir -p glibc/{opt/electron,proc,sys,dev,run,tmp,home/exam,usr/share/fonts,etc}
touch glibc/etc/resolv.conf glibc/etc/passwd
mkdir -p system/opt; mv glibc system/opt/glibc; mv electron system/opt/electron
mkdir -p system/usr/lib/exam-kiosk/apps
cat > system/usr/lib/exam-kiosk/apps/electron << 'APP'
#!/bin/bash
exec bwrap --ro-bind /opt/glibc / --dev-bind /dev /dev --proc /proc --ro-bind /sys /sys --bind /run /run --tmpfs /tmp \
  --bind /home/exam /home/exam --ro-bind /opt/electron /opt/electron --ro-bind /usr/share/fonts /usr/share/fonts \
  --ro-bind /etc/resolv.conf /etc/resolv.conf --ro-bind /etc/passwd /etc/passwd \
  /opt/electron/electron --ozone-platform=wayland /opt/electron/app
APP
chmod 0755 system/usr/lib/exam-kiosk/apps/electron
echo electron > "$build/bootfiles/apps"
mksquashfs system "$build/squashfs.img" "${squash[@]}" > /dev/null
echo "GLIBC system image with all of it: $(stat -c %s "$build/squashfs.img") bytes"
