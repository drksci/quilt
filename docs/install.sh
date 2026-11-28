#!/bin/sh
# Puts the ready-built git-quilt for this machine in ~/.local/bin, so `git quilt` works.
#   curl -fsSL https://drksci.github.io/quilt/install.sh | sh
set -e
version=${QUILT_VERSION:-0.1.1}
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) target=x86_64-unknown-linux-gnu ;;
  Linux-aarch64 | Linux-arm64) target=aarch64-unknown-linux-gnu ;;
  Darwin-arm64) target=aarch64-apple-darwin ;;
  Darwin-x86_64) target=x86_64-apple-darwin ;;
  *)
    echo "git quilt: there is no ready-built binary for $(uname -s) on $(uname -m)." >&2
    echo "Build it from source: cargo install --git https://github.com/drksci/quilt" >&2
    exit 1
    ;;
esac
base=${QUILT_RELEASE:-https://github.com/drksci/quilt/releases/download/v$version}
bin=${QUILT_BIN_DIR:-$HOME/.local/bin}
mkdir -p "$bin"
curl -fsSL "$base/git-quilt-$target.tar.gz" | tar -xz -C "$bin"
chmod +x "$bin/git-quilt"
echo "Installed $("$bin/git-quilt" --version) in $bin."
case ":$PATH:" in
  *":$bin:"*) echo "Run it as: git quilt status" ;;
  *) echo "Add $bin to your PATH, then run it as: git quilt status" ;;
esac
