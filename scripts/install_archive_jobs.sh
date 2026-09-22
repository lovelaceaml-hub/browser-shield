#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
REPO_DIR="$( cd "${SCRIPT_DIR}/.." && pwd )"
TEMPLATES_DIR="${REPO_DIR}/ops/launchagents"
TARGET_DIR="${HOME}/Library/LaunchAgents"
LOG_DIR="${HOME}/Library/Logs/BrowserShield"
DOMAIN="gui/$(id -u)"
PYTHON_BIN="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"

JOBS=(
    "com.anthony.browser-shield.watv-emergency-archive"
    "com.anthony.browser-shield.refresh-archive"
    "com.anthony.browser-shield.refresh-watv-truth"
)

echo "Installing Browser Shield scheduled archive LaunchAgents..."

mkdir -p "${TARGET_DIR}"
mkdir -p "${LOG_DIR}"

if [ ! -x "${PYTHON_BIN}" ]; then
    echo "Error: required Python 3.13 was not found at ${PYTHON_BIN}" >&2
    exit 1
fi

FAILED_BOOTSTRAPS=()

for LABEL in "${JOBS[@]}"; do
    PLIST_NAME="${LABEL}.plist"
    SOURCE_PLIST="${TEMPLATES_DIR}/${PLIST_NAME}"
    TARGET_PLIST="${TARGET_DIR}/${PLIST_NAME}"

    if [ ! -f "${SOURCE_PLIST}" ]; then
        echo "Error: ${SOURCE_PLIST} not found!" >&2
        FAILED_BOOTSTRAPS+=("${LABEL}")
        continue
    fi

    echo "Configuring ${LABEL}..."
    launchctl bootout "${DOMAIN}/${LABEL}" 2>/dev/null || true
    launchctl bootout "${DOMAIN}" "${TARGET_PLIST}" 2>/dev/null || true
    cp -f "${SOURCE_PLIST}" "${TARGET_PLIST}"
    if ! launchctl bootstrap "${DOMAIN}" "${TARGET_PLIST}"; then
        echo "Error: failed to bootstrap ${LABEL}" >&2
        FAILED_BOOTSTRAPS+=("${LABEL}")
    fi
done

echo ""
echo "=== LaunchAgent Status ==="
for LABEL in "${JOBS[@]}"; do
    echo "--- ${LABEL} ---"
    launchctl print "${DOMAIN}/${LABEL}" || true
    echo ""
done

if [ "${#FAILED_BOOTSTRAPS[@]}" -gt 0 ]; then
    echo "Error: failed to bootstrap the following jobs: ${FAILED_BOOTSTRAPS[*]}" >&2
    exit 1
fi

echo "Browser Shield scheduled archive jobs installed and verified."
