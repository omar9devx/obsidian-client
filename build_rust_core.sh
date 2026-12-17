#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$HOME/.cargo/bin:$PATH"

OUT_BIN="$ROOT_DIR/bin/obsidian-core"
STAMP_FILE="$ROOT_DIR/bin/.rust_build_stamp"
SRC_HASH="$(sha256sum "$ROOT_DIR/rust_core/Cargo.toml" "$ROOT_DIR"/rust_core/src/*.rs 2>/dev/null | sha256sum | awk '{print $1}')"

if [ -x "$OUT_BIN" ] && [ -f "$STAMP_FILE" ] && [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" = "$SRC_HASH" ] && [ "${OBSIDIAN_CLEAN_BUILD:-0}" -ne 1 ]; then
  echo "[Obsidian Rust] Native obsidian-core is up-to-date (cached)."
  exit 0
fi

if ! command -v cargo >/dev/null 2>&1; then
  echo "[Obsidian Rust] Cargo not found — auto-installing minimal Rust toolchain via rustup..."
  curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable --no-modify-path
  export PATH="$HOME/.cargo/bin:$PATH"
fi

if ! command -v cargo >/dev/null 2>&1; then
  echo "[Obsidian Rust] Warning: Cargo still unavailable; falling back to Python Turbo Engine."
  exit 0
fi

JOBS="$(nproc 2>/dev/null || echo 4)"
export CARGO_INCREMENTAL=1
if command -v sccache >/dev/null 2>&1; then
  export RUSTC_WRAPPER=sccache
fi

echo "[Obsidian Rust] Building native 41-command modular Rust core (obsidian-core, -j ${JOBS})..."
(cd "$ROOT_DIR/rust_core" && LOCK_FLAG=()
[ -f "Cargo.lock" ] && LOCK_FLAG=("--locked")
echo "ℹ️ Toolchain: $(rustc --version 2>/dev/null || echo unknown)"
cargo build --release "${LOCK_FLAG[@]}" -j "$JOBS")
mkdir -p "$ROOT_DIR/bin"
cp "$ROOT_DIR/rust_core/target/release/obsidian-core" "$OUT_BIN"
chmod +x "$OUT_BIN"
command -v strip >/dev/null 2>&1 && strip --strip-all "$OUT_BIN" 2>/dev/null || true
printf '%s' "$SRC_HASH" > "$STAMP_FILE"
echo "[Obsidian Rust] Native Rust core ready: $OUT_BIN"
