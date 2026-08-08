#!/bin/bash
set -e

PLIST_NAME="com.anthony.browser-shield.helper.plist"
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
SOURCE_PLIST="${SCRIPT_DIR}/${PLIST_NAME}"
TARGET_DIR="${HOME}/Library/LaunchAgents"
TARGET_PLIST="${TARGET_DIR}/${PLIST_NAME}"
LOG_DIR="${HOME}/Library/Logs/BrowserShield"

echo "Installing Browser Shield Mac Helper Daemon LaunchAgent..."

mkdir -p "${TARGET_DIR}"
mkdir -p "${LOG_DIR}"

if [ -f "${SOURCE_PLIST}" ]; then
    cp -f "${SOURCE_PLIST}" "${TARGET_PLIST}"
    echo "Copied ${PLIST_NAME} to ${TARGET_DIR}"
else
    echo "Error: ${SOURCE_PLIST} not found!"
    exit 1
fi

echo "Reloading launchd service..."
launchctl unload "${TARGET_PLIST}" 2>/dev/null || true
launchctl load "${TARGET_PLIST}"

echo "Helper Daemon installed and loaded successfully."
echo "Check status at: http://127.0.0.1:8765/status"
