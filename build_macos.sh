#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "[Obsidian macOS Build] ERROR: This script must be run on macOS (MacBook / Mac)." >&2
  exit 1
fi

ARCH="$(uname -m)"
UNIVERSAL=0
if [[ "${1:-}" == "--universal" ]]; then
  UNIVERSAL=1
  ARCH="universal2"
fi
VERSION="2.3.0"
APP_NAME="ObsidianClient.app"
DMG_NAME="ObsidianClient-${VERSION}-macOS-${ARCH}.dmg"

echo "[Obsidian macOS Build] Building Obsidian Client v${VERSION} for macOS (${ARCH})..."

# 1. Verify Xcode CLI tools, Python 3, and Rust
if ! xcode-select -p >/dev/null 2>&1; then
  echo "[Obsidian macOS Build] Xcode Command Line Tools missing. Installing..."
  xcode-select --install || true
  echo "[Obsidian macOS Build] Re-run ./build_macos.sh after Xcode CLI Tools finish installing."
  exit 1
fi

PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "[Obsidian macOS Build] ERROR: python3 not found. Install via Homebrew: brew install python" >&2
  exit 1
fi

if ! command -v cargo >/dev/null 2>&1; then
  if [[ -f "$HOME/.cargo/env" ]]; then
    # shellcheck disable=SC1091
    source "$HOME/.cargo/env"
  fi
fi
if ! command -v cargo >/dev/null 2>&1; then
  echo "[Obsidian macOS Build] Installing Rust toolchain via rustup..."
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  # shellcheck disable=SC1091
  source "$HOME/.cargo/env"
fi

# 2. Python virtual environment + dependencies (including macOS WKWebView PyObjC)
echo "[Obsidian macOS Build] Setting up Python virtual environment (.venv)..."
if [[ ! -d ".venv" ]]; then
  "$PYTHON_BIN" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt "pyinstaller>=6.11,<7.0"

# 3. Generate macOS .icns icon from PNG if missing
if [[ ! -f "ui/icons/obsidian.icns" && -f "ui/icons/obsidian-256.png" ]] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  echo "[Obsidian macOS Build] Generating ui/icons/obsidian.icns..."
  ICONSET_DIR="build/obsidian.iconset"
  rm -rf "$ICONSET_DIR"
  mkdir -p "$ICONSET_DIR"
  for sz in 16 32 64 128 256; do
    sips -z "$sz" "$sz" ui/icons/obsidian-256.png --out "${ICONSET_DIR}/icon_${sz}x${sz}.png" >/dev/null
  done
  sips -z 32 32 ui/icons/obsidian-256.png --out "${ICONSET_DIR}/icon_16x16@2x.png" >/dev/null
  sips -z 64 64 ui/icons/obsidian-256.png --out "${ICONSET_DIR}/icon_32x32@2x.png" >/dev/null
  sips -z 256 256 ui/icons/obsidian-256.png --out "${ICONSET_DIR}/icon_128x128@2x.png" >/dev/null
  sips -z 512 512 ui/icons/obsidian-256.png --out "${ICONSET_DIR}/icon_256x256@2x.png" >/dev/null
  iconutil -c icns "$ICONSET_DIR" -o ui/icons/obsidian.icns
  rm -rf "$ICONSET_DIR"
fi

# 4. Build native Rust core (bin/obsidian-core)
echo "[Obsidian macOS Build] Compiling obsidian-core (release) for macOS (${ARCH})..."
mkdir -p bin
if [[ "$UNIVERSAL" -eq 1 ]] && command -v lipo >/dev/null 2>&1; then
  rustup target add aarch64-apple-darwin x86_64-apple-darwin >/dev/null 2>&1 || true
  (cd rust_core && cargo build --release --target aarch64-apple-darwin && cargo build --release --target x86_64-apple-darwin && cargo test --quiet)
  lipo -create rust_core/target/aarch64-apple-darwin/release/obsidian-core rust_core/target/x86_64-apple-darwin/release/obsidian-core -output bin/obsidian-core
else
  (cd rust_core && cargo build --release && cargo test --quiet)
  cp -f rust_core/target/release/obsidian-core bin/obsidian-core
fi
chmod +x bin/obsidian-core

# 5. Run developer doctor & full test suite
echo "[Obsidian macOS Build] Running developer doctor & test suite..."
python dev.py doctor
python dev.py test

# 6. Build ObsidianClient.app via PyInstaller
echo "[Obsidian macOS Build] Packaging ${APP_NAME}..."
rm -rf "dist/${APP_NAME}" "dist/ObsidianClient"
python -m PyInstaller --noconfirm --workpath build/pyi_macos ObsidianClient.spec

if [[ ! -d "dist/${APP_NAME}" ]]; then
  echo "[Obsidian macOS Build] ERROR: dist/${APP_NAME} was not created." >&2
  exit 1
fi

# 7. Ad-hoc sign .app bundle (required on Apple Silicon macOS)
echo "[Obsidian macOS Build] Ad-hoc signing ${APP_NAME}..."
xattr -cr "dist/${APP_NAME}" 2>/dev/null || true
find "dist/${APP_NAME}" -name "obsidian-core" -type f -exec chmod +x {} + 2>/dev/null || true
codesign --force --deep --sign - "dist/${APP_NAME}"
codesign --verify --deep --strict "dist/${APP_NAME}" || true

# 8. Build drag-to-Applications DMG
echo "[Obsidian macOS Build] Creating ${DMG_NAME}..."
DMG_STAGE="build/dmg_stage"
rm -rf "$DMG_STAGE" "dist/${DMG_NAME}"
mkdir -p "$DMG_STAGE"
cp -R "dist/${APP_NAME}" "$DMG_STAGE/"
ln -s /Applications "$DMG_STAGE/Applications"
hdiutil create -volname "Obsidian Client" -srcfolder "$DMG_STAGE" -ov -format UDZO "dist/${DMG_NAME}"
rm -rf "$DMG_STAGE"

shasum -a 256 "dist/${DMG_NAME}" > "dist/${DMG_NAME}.sha256"

echo ""
echo "[Obsidian macOS Build] SUCCESS!"
echo "  App Bundle : dist/${APP_NAME}"
echo "  Installer  : dist/${DMG_NAME}"
echo "  SHA-256    : $(cat "dist/${DMG_NAME}.sha256")"
echo "  Note       : If macOS Gatekeeper warns on first open, run: xattr -cr /Applications/ObsidianClient.app"
