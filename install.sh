#!/bin/sh
# NodeWatch installer for macOS (and Linux).
#
# From a clone:
#     ./install.sh
#
# One command on a Mac (after this branch is on main):
#     curl -fsSL https://raw.githubusercontent.com/m-fin/nodewatch/main/install.sh | sh
#
# Installs the dashboard as a launchd agent on macOS, serving:
#     http://localhost:8787
# and the Mac's LAN IP on the same port.
set -eu

PREFIX="${PREFIX:-$HOME/.local}"
BINDIR="$PREFIX/bin"
SHARE="$PREFIX/share/nodewatch"
CONFIG_DIR="$HOME/.config/nodewatch"
PORT="${NODEWATCH_PORT:-8787}"
REPO_RAW="https://raw.githubusercontent.com/m-fin/nodewatch/main"
LABEL="com.mfin.nodewatch"

if ! command -v python3 >/dev/null 2>&1; then
  echo "NodeWatch needs python3. On a Mac: brew install python." >&2
  exit 1
fi

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || true)
mkdir -p "$BINDIR" "$SHARE" "$CONFIG_DIR"

copy_tree() {
  src="$1"
  if [ -f "$src/nodewatch" ] && [ -d "$src/nw" ]; then
    cp "$src/nodewatch" "$SHARE/nodewatch"
    rm -rf "$SHARE/nw"
    cp -R "$src/nw" "$SHARE/nw"
    return 0
  fi
  return 1
}

if [ -n "$HERE" ] && copy_tree "$HERE"; then
  :
else
  echo "Downloading NodeWatch..."
  TMP=$(mktemp -d)
  curl -fsSL "https://github.com/m-fin/nodewatch/archive/refs/heads/main.tar.gz" | tar -xz -C "$TMP"
  copy_tree "$TMP/nodewatch-main"
  rm -rf "$TMP"
fi

chmod 755 "$SHARE/nodewatch"
cat > "$BINDIR/nodewatch" <<EOF
#!/bin/sh
exec python3 "$SHARE/nodewatch" "\$@"
EOF
chmod 755 "$BINDIR/nodewatch"

python3 - <<PY
from pathlib import Path
import json, sys
sys.path.insert(0, "$SHARE")
from nw.config import DEFAULTS, migrate_config
path = Path("$CONFIG_DIR/config.json")
if not path.exists():
    path.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
    print("Wrote", path)
elif migrate_config(path):
    print("Updated", path, "(Helios RPC moved to port 8546)")
PY

OS=$(uname -s)
if [ "$OS" = "Darwin" ]; then
  PLIST="$HOME/Library/LaunchAgents/${LABEL}.plist"
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${BINDIR}/nodewatch</string>
    <string>--serve</string>
    <string>--port</string>
    <string>${PORT}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>WorkingDirectory</key>
  <string>${SHARE}</string>
  <key>StandardOutPath</key>
  <string>${CONFIG_DIR}/nodewatch.log</string>
  <key>StandardErrorPath</key>
  <string>${CONFIG_DIR}/nodewatch.err</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
</dict>
</plist>
EOF
  launchctl bootout "gui/$(id -u)/${LABEL}" >/dev/null 2>&1 || true
  launchctl unload "$PLIST" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null || launchctl load "$PLIST"
  echo "launchd agent ${LABEL} loaded"
fi

echo "Installed $BINDIR/nodewatch"
echo "Dashboard: http://localhost:${PORT}"
LAN=$(python3 - <<'PY'
import socket
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("1.1.1.1", 80))
    print(s.getsockname()[0])
    s.close()
except Exception:
    pass
PY
)
if [ -n "$LAN" ]; then
  echo "LAN:       http://${LAN}:${PORT}"
fi
case ":$PATH:" in
  *":$BINDIR:"*) ;;
  *) echo "Note: $BINDIR is not on your PATH. Add: export PATH=\"$BINDIR:\$PATH\"" ;;
esac

echo
echo "Optional: install Helios for a verified Ethereum light client:"
echo "  curl -fsSL https://raw.githubusercontent.com/a16z/helios/master/heliosup/install | bash"
echo "  heliosup"
echo "NodeWatch will start Helios on 127.0.0.1:8546 if ~/.helios/bin/helios exists."
echo "A local RPC is trusted only when chainId is 1 (Anvil/Hardhat on 8545 are ignored)."
echo
echo "Hotspot panel needs USB debugging on the Pixel and: adb devices"
echo "Starlink dish stats appear only when 192.168.100.1:9200 is reachable."
