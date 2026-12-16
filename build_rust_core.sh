#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$HOME/.cargo/bin:$PATH"

if ! command -v cargo >/dev/null 2>&1; then
  echo "[Obsidian Rust] Cargo not found — auto-installing minimal Rust toolchain via rustup..."
  curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable --no-modify-path
  export PATH="$HOME/.cargo/bin:$PATH"
fi

if ! command -v cargo >/dev/null 2>&1; then
  echo "[Obsidian Rust] Warning: Cargo still unavailable; falling back to Python Turbo Engine."
  exit 0
fi

echo "[Obsidian Rust] Building native Rust core (obsidian-core)..."
(cd "$ROOT_DIR/rust_core" && cargo build --release)
mkdir -p "$ROOT_DIR/bin"
cp "$ROOT_DIR/rust_core/target/release/obsidian-core" "$ROOT_DIR/bin/obsidian-core"
chmod +x "$ROOT_DIR/bin/obsidian-core"
echo "[Obsidian Rust] Native Rust core ready: $ROOT_DIR/bin/obsidian-core"
