#!/usr/bin/env bash
# ==============================================================================
# Obsidian Client v2.4 — Portable Linux AppImage Builder (x86_64 & aarch64)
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

echo "🔨 Building Obsidian Client v2.4 Linux AppImage for ${APPIMAGETOOL_ARCH}..."

# 1. Ensure venv + PyInstaller (cached via requirements.txt sha256 stamp for fast rebuilds)
if [ ! -f ".venv/bin/activate" ]; then
  rm -rf .venv
  python3 -m venv --system-site-packages .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

REQ_HASH="$(sha256sum requirements.txt | awk '{print $1}')"
STAMP_FILE=".venv/.deps_stamp"
if [ ! -f "$STAMP_FILE" ] || [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" != "$REQ_HASH" ] || ! python -m PyInstaller --version >/dev/null 2>&1; then
  pip install --prefer-binary "pyinstaller>=6.11,<7.0"
  pip install --prefer-binary --no-compile -r requirements.txt
  printf '%s' "$REQ_HASH" > "$STAMP_FILE"
fi

# 1.5 Build native Rust core unless already built by build.sh
if [ "${OBSIDIAN_SKIP_RUST_BUILD:-0}" -ne 1 ]; then
  bash ./build_rust_core.sh || true
fi

# 2. Build standalone Linux binary via PyInstaller (incremental cache by default; pass --clean to wipe)
PYI_FLAGS=("--noconfirm" "--workpath" "build/pyi_linux")
if [ "${OBSIDIAN_CLEAN_BUILD:-0}" -eq 1 ]; then
  PYI_FLAGS+=("--clean")
fi
PYTHONOPTIMIZE=2 pyinstaller "${PYI_FLAGS[@]}" ObsidianClient.spec

# 3. Assemble AppDir
APPDIR="build/ObsidianClient.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/256x256/apps" "$APPDIR/usr/share/applications"

cp -f dist/ObsidianClient "$APPDIR/usr/bin/ObsidianClient"
chmod +x "$APPDIR/usr/bin/ObsidianClient"
command -v strip >/dev/null 2>&1 && strip --strip-unneeded "$APPDIR/usr/bin/ObsidianClient" 2>/dev/null || true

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
    if [ -z "${APPIMAGETOOL_SHA256:-}" ]; then
      echo "❌ Refusing to download unverified appimagetool. Install appimagetool locally or export APPIMAGETOOL_SHA256=<expected_sha256>." >&2
      exit 1
    fi
    echo "⬇️ Downloading appimagetool for ${APPIMAGETOOL_ARCH}..."
    curl -fSL \
      "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${APPIMAGETOOL_ARCH}.AppImage" \
      -o "${APPIMAGETOOL_BIN}.tmp"
    echo "${APPIMAGETOOL_SHA256}  ${APPIMAGETOOL_BIN}.tmp" | sha256sum -c -
    mv -f "${APPIMAGETOOL_BIN}.tmp" "$APPIMAGETOOL_BIN"
    chmod +x "$APPIMAGETOOL_BIN"
  fi
fi

# 5. Package AppImage with fast zstd compression (fallback to default if unsupported)
OUTPUT_APPIMAGE="dist/ObsidianClient-${APPIMAGETOOL_ARCH}.AppImage"
if ! ARCH="${APPIMAGETOOL_ARCH}" APPIMAGE_EXTRACT_AND_RUN=1 \
  "$APPIMAGETOOL_BIN" --comp zstd "$APPDIR" "$OUTPUT_APPIMAGE" 2>/dev/null; then
  ARCH="${APPIMAGETOOL_ARCH}" APPIMAGE_EXTRACT_AND_RUN=1 \
    "$APPIMAGETOOL_BIN" "$APPDIR" "$OUTPUT_APPIMAGE"
fi

chmod +x "$OUTPUT_APPIMAGE"
echo "✅ Built portable Linux AppImage: ${OUTPUT_APPIMAGE}"
