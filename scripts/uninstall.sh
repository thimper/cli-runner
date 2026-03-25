#!/usr/bin/env bash
# cli-runner uninstall script for Linux and macOS.
#
# Usage:
#   ./scripts/uninstall.sh              # stop service + remove registration
#   ./scripts/uninstall.sh --purge      # also remove .venv

set -euo pipefail

SERVICE_NAME="cli-runner-proxy"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"

PURGE=false
for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=true ;;
        -h|--help)
            echo "Usage: $0 [--purge]"
            exit 0
            ;;
    esac
done

info()  { echo "[INFO]  $*"; }
ok()    { echo "[OK]    $*"; }

OS="$(uname -s)"

case "$OS" in
Linux)
    UNIT_FILE="$HOME/.config/systemd/user/$SERVICE_NAME.service"
    if [ -f "$UNIT_FILE" ]; then
        info "Stopping and disabling systemd user service ..."
        systemctl --user stop "$SERVICE_NAME" 2>/dev/null || true
        systemctl --user disable "$SERVICE_NAME" 2>/dev/null || true
        rm -f "$UNIT_FILE"
        systemctl --user daemon-reload
        ok "systemd service removed."
    else
        info "No systemd service found, skipping."
    fi
    ;;

Darwin)
    PLIST_LABEL="com.cli-runner-proxy"
    PLIST_FILE="$HOME/Library/LaunchAgents/$PLIST_LABEL.plist"
    LOG_DIR="$HOME/Library/Logs/cli-runner"
    if [ -f "$PLIST_FILE" ]; then
        info "Unloading LaunchAgent ..."
        launchctl bootout "gui/$(id -u)/$PLIST_LABEL" 2>/dev/null || true
        rm -f "$PLIST_FILE"
        ok "LaunchAgent removed."
    else
        info "No LaunchAgent found, skipping."
    fi
    if [ -d "$LOG_DIR" ]; then
        rm -rf "$LOG_DIR"
        info "Removed log directory: $LOG_DIR"
    fi
    ;;

*)
    info "Unsupported OS: $OS. Try scripts/uninstall.ps1 on Windows."
    exit 1
    ;;
esac

if $PURGE; then
    if [ -d "$VENV_DIR" ]; then
        info "Removing virtual environment: $VENV_DIR"
        rm -rf "$VENV_DIR"
        ok "Virtual environment removed."
    fi
fi

ok "cli-runner uninstalled."
