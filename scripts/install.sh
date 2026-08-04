#!/usr/bin/env bash
# cli-runner install script for Linux and macOS.
#
# Usage:
#   ./scripts/install.sh              # install + register as auto-start service
#   ./scripts/install.sh --no-service # install only, skip service registration
#
# What it does:
#   1. Creates a Python venv (if not present) and installs dependencies
#   2. Linux  — installs a systemd user service (auto-start on login)
#   3. macOS  — installs a launchd LaunchAgent (auto-start on login)

set -euo pipefail

# ─── Config ───────────────────────────────────────────────────────────
SERVICE_NAME="cli-runner-proxy"
DEFAULT_HOST="127.0.0.1"
DEFAULT_PORT="3456"
# ──────────────────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"

NO_SERVICE=false
HOST="${CLI_RUNNER_HOST:-$DEFAULT_HOST}"
PORT="${CLI_RUNNER_PORT:-$DEFAULT_PORT}"

for arg in "$@"; do
    case "$arg" in
        --no-service) NO_SERVICE=true ;;
        --host=*)     HOST="${arg#--host=}" ;;
        --port=*)     PORT="${arg#--port=}" ;;
        -h|--help)
            echo "Usage: $0 [--no-service] [--host=HOST] [--port=PORT]"
            exit 0
            ;;
    esac
done

info()  { echo "[INFO]  $*"; }
ok()    { echo "[OK]    $*"; }
err()   { echo "[ERROR] $*" >&2; exit 1; }

# ─── 1. Check Python ─────────────────────────────────────────────────
PYTHON=""
for candidate in python3 python; do
    if command -v "$candidate" &>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done
[ -z "$PYTHON" ] && err "Python 3.10+ is required but not found in PATH."

PY_VERSION=$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PY_MAJOR=$("$PYTHON" -c 'import sys; print(sys.version_info.major)')
PY_MINOR=$("$PYTHON" -c 'import sys; print(sys.version_info.minor)')

if [ "$PY_MAJOR" -lt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 10 ]; }; then
    err "Python >= 3.10 required, found $PY_VERSION"
fi
info "Using Python $PY_VERSION ($PYTHON)"

# ─── 2. Create venv & install ────────────────────────────────────────
if [ ! -d "$VENV_DIR" ]; then
    info "Creating virtual environment at $VENV_DIR ..."
    "$PYTHON" -m venv "$VENV_DIR"
fi

info "Installing cli-runner with server dependencies ..."
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -e "$PROJECT_DIR[server]"
ok "Dependencies installed."

# Verify the server module can be imported
"$VENV_DIR/bin/python" -c "from cli_runner.server.app import create_app" \
    || err "Failed to import cli_runner.server — check installation."
ok "Server module verified."

if $NO_SERVICE; then
    ok "Installation complete (service registration skipped)."
    echo ""
    echo "To start manually:"
    echo "  $VENV_DIR/bin/python -m cli_runner.server --host $HOST --port $PORT"
    exit 0
fi

# ─── 3. Build runtime PATH for the service ──────────────────────────
# Capture the installer's current PATH (which sees the user's tools like
# claude / codex / gemini wherever they live — ~/.local/bin, nvm, homebrew,
# pyenv, etc.) and prepend the venv. systemd / launchd otherwise start with
# a minimal PATH that won't find these binaries.
RUNTIME_PATH=""
_seen=":"
for p in "$VENV_DIR/bin" $(echo "$PATH" | tr ':' ' ') /usr/local/bin /usr/bin /bin; do
    [ -z "$p" ] && continue
    case "$_seen" in
        *":$p:"*) ;;
        *)
            _seen="$_seen$p:"
            if [ -z "$RUNTIME_PATH" ]; then
                RUNTIME_PATH="$p"
            else
                RUNTIME_PATH="$RUNTIME_PATH:$p"
            fi
            ;;
    esac
done
info "Service PATH: $RUNTIME_PATH"

# Probe for the CLI backends so the user knows up-front if any are missing.
_missing=""
for tool in claude codex gemini; do
    if ! PATH="$RUNTIME_PATH" command -v "$tool" >/dev/null 2>&1; then
        _missing="$_missing $tool"
    fi
done
if [ -n "$_missing" ]; then
    echo "[WARN]  CLI backend(s) not found on service PATH:$_missing"
    echo "        cli-runner will return errors for those models until you install them"
    echo "        and re-run this script (or restart the service)."
fi

OS="$(uname -s)"

case "$OS" in
# ───────────────────── Linux (systemd) ─────────────────────
Linux)
    if ! command -v systemctl &>/dev/null; then
        err "systemd not found. Use --no-service and manage the process manually."
    fi

    UNIT_DIR="$HOME/.config/systemd/user"
    UNIT_FILE="$UNIT_DIR/$SERVICE_NAME.service"
    mkdir -p "$UNIT_DIR"

    info "Writing systemd user service → $UNIT_FILE"
    cat > "$UNIT_FILE" <<UNIT
[Unit]
Description=CLI Runner OpenAI-compatible Proxy
After=network.target

[Service]
Type=simple
WorkingDirectory=$PROJECT_DIR
ExecStart=$VENV_DIR/bin/python -m cli_runner.server --host $HOST --port $PORT
Restart=on-failure
RestartSec=5
Environment=PATH=$RUNTIME_PATH

[Install]
WantedBy=default.target
UNIT

    systemctl --user daemon-reload
    systemctl --user enable "$SERVICE_NAME"
    systemctl --user restart "$SERVICE_NAME"

    ok "systemd user service installed and started."
    echo ""
    echo "Useful commands:"
    echo "  systemctl --user status  $SERVICE_NAME"
    echo "  systemctl --user restart $SERVICE_NAME"
    echo "  journalctl --user -u $SERVICE_NAME -f"
    echo ""
    echo "The service auto-starts on login. To also start at boot (without login):"
    echo "  sudo loginctl enable-linger $(whoami)"
    ;;

# ───────────────────── macOS (launchd) ─────────────────────
Darwin)
    PLIST_DIR="$HOME/Library/LaunchAgents"
    PLIST_LABEL="com.cli-runner-proxy"
    PLIST_FILE="$PLIST_DIR/$PLIST_LABEL.plist"
    LOG_DIR="$HOME/Library/Logs/cli-runner"
    mkdir -p "$PLIST_DIR" "$LOG_DIR"

    # Unload if already loaded
    launchctl bootout "gui/$(id -u)/$PLIST_LABEL" 2>/dev/null || true

    info "Writing LaunchAgent → $PLIST_FILE"
    cat > "$PLIST_FILE" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$PLIST_LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$VENV_DIR/bin/python</string>
        <string>-m</string>
        <string>cli_runner.server</string>
        <string>--host</string>
        <string>$HOST</string>
        <string>--port</string>
        <string>$PORT</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$LOG_DIR/stdout.log</string>
    <key>StandardErrorPath</key>
    <string>$LOG_DIR/stderr.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>$RUNTIME_PATH</string>
    </dict>
</dict>
</plist>
PLIST

    launchctl bootstrap "gui/$(id -u)" "$PLIST_FILE"

    ok "LaunchAgent installed and started."
    echo ""
    echo "Useful commands:"
    echo "  launchctl kickstart -k gui/$(id -u)/$PLIST_LABEL   # restart"
    echo "  launchctl print gui/$(id -u)/$PLIST_LABEL          # status"
    echo "  tail -f $LOG_DIR/stderr.log                         # logs"
    ;;

*)
    err "Unsupported OS: $OS. Use --no-service or try scripts/install.ps1 on Windows."
    ;;
esac

echo ""
ok "cli-runner is running at http://$HOST:$PORT"
echo "  Health check:  curl http://$HOST:$PORT/health"
echo "  Models:        curl http://$HOST:$PORT/v1/models"
