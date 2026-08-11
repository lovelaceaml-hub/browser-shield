#!/bin/bash
set -euo pipefail

PLIST_NAME="com.anthony.browser-shield.helper.plist"
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
SOURCE_PLIST="${SCRIPT_DIR}/${PLIST_NAME}"
TARGET_DIR="${HOME}/Library/LaunchAgents"
TARGET_PLIST="${TARGET_DIR}/${PLIST_NAME}"
LOG_DIR="${HOME}/Library/Logs/BrowserShield"
LABEL="com.anthony.browser-shield.helper"
DOMAIN="gui/$(id -u)"
PYTHON_BIN="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"

echo "Installing Browser Shield Mac Helper Daemon LaunchAgent..."

mkdir -p "${TARGET_DIR}"
mkdir -p "${LOG_DIR}"

if [ ! -x "${PYTHON_BIN}" ]; then
    echo "Error: required Python 3.13 was not found at ${PYTHON_BIN}" >&2
    exit 1
fi

if [ ! -f "${SOURCE_PLIST}" ]; then
    echo "Error: ${SOURCE_PLIST} not found!"
    exit 1
fi

echo "Replacing any existing launchd service..."
launchctl bootout "${DOMAIN}" "${TARGET_PLIST}" 2>/dev/null || true
cp -f "${SOURCE_PLIST}" "${TARGET_PLIST}"
launchctl bootstrap "${DOMAIN}" "${TARGET_PLIST}"
launchctl kickstart -k "${DOMAIN}/${LABEL}"

echo "Helper Daemon installed and loaded successfully."
echo "Check status at: http://127.0.0.1:8765/status"
