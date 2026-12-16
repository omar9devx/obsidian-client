#!/usr/bin/env bash
# ==============================================================================
# Obsidian Client v2 — Portable Linux AppImage Builder (x86_64 & aarch64)
# Produces: dist/ObsidianClient-<arch>.AppImage
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

ARCH="$(uname -m)"
if [ "$ARCH" = "x86_64" ]; then
  APPIMAGETOOL_ARCH="x86_64"
elif [ "$ARCH" = "aarch64" ] || [ "$ARCH" = "arm64" ]; then
  APPIMAGETOOL_ARCH="aarch64"
else
  APPIMAGETOOL_ARCH="$ARCH"
fi

echo "🔨 Building Obsidian Client Linux AppImage for ${APPIMAGETOOL_ARCH}..."

# 1. Ensure venv + PyInstaller
if [ ! -f ".venv/bin/activate" ]; then
  rm -rf .venv
  python3 -m venv --system-site-packages .venv
fi
source .venv/bin/activate
pip install --upgrade pip pyinstaller
pip install -r requirements.txt

# 1.5 Build native Rust core so it is bundled internally inside the AppImage
bash ./build_rust_core.sh || true

# 2. Build standalone Linux binary via PyInstaller
pyinstaller --clean --noconfirm ObsidianClient.spec

# 3. Assemble AppDir
APPDIR="build/ObsidianClient.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/256x256/apps" "$APPDIR/usr/share/applications"

cp -f dist/ObsidianClient "$APPDIR/usr/bin/ObsidianClient"
chmod +x "$APPDIR/usr/bin/ObsidianClient"

cp -f ui/icons/obsidian-256.png "$APPDIR/obsidian-client.png"
cp -f ui/icons/obsidian-256.png "$APPDIR/usr/share/icons/hicolor/256x256/apps/obsidian-client.png"
cp -f assets/obsidian-client.desktop "$APPDIR/obsidian-client.desktop"
cp -f assets/obsidian-client.desktop "$APPDIR/usr/share/applications/obsidian-client.desktop"

cat > "$APPDIR/AppRun" << 'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
# Safe WebKitGTK rendering on old Intel HD, AMD, and NVIDIA Linux systems
export WEBKIT_DISABLE_DMABUF_RENDERER="${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
export GDK_BACKEND="${GDK_BACKEND:-x11,wayland}"
exec "$HERE/usr/bin/ObsidianClient" "$@"
EOF
chmod +x "$APPDIR/AppRun"

# 4. Obtain appimagetool if not installed
APPIMAGETOOL_BIN="$(command -v appimagetool || true)"
if [ -z "$APPIMAGETOOL_BIN" ]; then
  APPIMAGETOOL_BIN="build/appimagetool-${APPIMAGETOOL_ARCH}.AppImage"
  if [ ! -x "$APPIMAGETOOL_BIN" ]; then
    echo "⬇️ Downloading appimagetool for ${APPIMAGETOOL_ARCH}..."
    curl -fSL \
      "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${APPIMAGETOOL_ARCH}.AppImage" \
      -o "$APPIMAGETOOL_BIN"
    chmod +x "$APPIMAGETOOL_BIN"
  fi
fi

# 5. Package AppImage (works even in Docker/CI without FUSE via APPIMAGE_EXTRACT_AND_RUN=1)
OUTPUT_APPIMAGE="dist/ObsidianClient-${APPIMAGETOOL_ARCH}.AppImage"
ARCH="${APPIMAGETOOL_ARCH}" APPIMAGE_EXTRACT_AND_RUN=1 \
  "$APPIMAGETOOL_BIN" "$APPDIR" "$OUTPUT_APPIMAGE"

chmod +x "$OUTPUT_APPIMAGE"
echo "✅ Built portable Linux AppImage: ${OUTPUT_APPIMAGE}"
