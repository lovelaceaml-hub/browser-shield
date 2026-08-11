#!/bin/bash
set -euo pipefail

PLIST_NAME="com.anthony.browser-shield.helper.plist"
TARGET_PLIST="${HOME}/Library/LaunchAgents/${PLIST_NAME}"
DOMAIN="gui/$(id -u)"

echo "Stopping Browser Shield Mac Helper Daemon LaunchAgent..."
launchctl bootout "${DOMAIN}" "${TARGET_PLIST}" 2>/dev/null || true

if [ -f "${TARGET_PLIST}" ]; then
    rm "${TARGET_PLIST}"
    echo "Removed ${TARGET_PLIST}"
fi

echo "Browser Shield Mac Helper Daemon is uninstalled. Logs remain in ${HOME}/Library/Logs/BrowserShield."
