#!/bin/sh
# NodeWatch installer for macOS and Linux (Homebrew-style: one command, no sudo by default).
#
# From a clone of this repo:
#     ./install.sh
#
# Or straight from GitHub:
#     curl -fsSL https://raw.githubusercontent.com/m-fin/nodewatch/main/install.sh | sh
#
# Installs the "nodewatch" command into ~/.local/bin (override with PREFIX=/some/dir).
# Set PREFIX=/usr/local to install system-wide (may need sudo).
set -eu

PREFIX="${PREFIX:-$HOME/.local}"
BINDIR="$PREFIX/bin"
REPO_RAW="https://raw.githubusercontent.com/m-fin/nodewatch/main"

if ! command -v python3 >/dev/null 2>&1; then
  echo "NodeWatch needs python3. On a Mac: brew install python. On Debian/Ubuntu: sudo apt install python3." >&2
  exit 1
fi

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || true)
mkdir -p "$BINDIR"

if [ -n "$HERE" ] && [ -f "$HERE/nodewatch" ]; then
  cp "$HERE/nodewatch" "$BINDIR/nodewatch"
else
  echo "Downloading nodewatch..."
  curl -fsSL "$REPO_RAW/nodewatch" -o "$BINDIR/nodewatch"
fi
chmod 755 "$BINDIR/nodewatch"

echo "Installed $BINDIR/nodewatch"
case ":$PATH:" in
  *":$BINDIR:"*) ;;
  *) echo "Note: $BINDIR is not on your PATH. Add this to your shell profile:"
     echo "  export PATH=\"$BINDIR:\$PATH\"" ;;
esac

echo
"$BINDIR/nodewatch" || true
