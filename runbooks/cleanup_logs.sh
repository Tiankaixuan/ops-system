#!/usr/bin/env bash
# Runbook: Log Cleanup
# Cleans up old log files to free disk space.
# Only removes rotated/compressed logs and temp files.
#
# Environment variables:
#   DEVICE          - target device name
#   INCIDENT_ID     - triggering incident ID

set -euo pipefail

DEVICE="${DEVICE:-$(hostname)}"
LOG_AGE_DAYS="${LOG_AGE_DAYS:-7}"
DRY_RUN="${DRY_RUN:-false}"

echo "=== Log Cleanup Runbook ==="
echo "Device: ${DEVICE}"
echo "Max log age: ${LOG_AGE_DAYS} days"
echo "Dry run: ${DRY_RUN}"
echo "Time: $(date -Iseconds)"
echo ""

# Calculate disk before
DISK_BEFORE=$(df -BM / | tail -1 | awk '{print $3}')
echo "Disk usage before: ${DISK_BEFORE}"

TOTAL_FREED=0

cleanup_dir() {
    local dir="$1"
    local pattern="$2"
    local desc="$3"

    if [ ! -d "${dir}" ]; then
        echo "SKIP: ${dir} does not exist"
        return 0
    fi

    echo ""
    echo "--- Cleaning ${desc} (${dir}) ---"

    local count=0
    local freed=0

    while IFS= read -r -d '' file; do
        local size
        size=$(stat -c%s "${file}" 2>/dev/null || echo 0)
        if [ "${DRY_RUN}" = "true" ]; then
            echo "DRY RUN: Would remove ${file} ($(numfmt --to=iec ${size}))"
        else
            rm -f "${file}"
            echo "Removed: ${file} ($(numfmt --to=iec ${size}))"
        fi
        count=$((count + 1))
        freed=$((freed + size))
    done < <(find "${dir}" -maxdepth 3 -name "${pattern}" -mtime "+${LOG_AGE_DAYS}" -print0 2>/dev/null)

    echo "${desc}: ${count} files, $(numfmt --to=iec ${freed})"
    TOTAL_FREED=$((TOTAL_FREED + freed))
}

# Clean rotated logs
cleanup_dir "/var/log" "*.gz" "Compressed logs"
cleanup_dir "/var/log" "*.old" "Old log files"
cleanup_dir "/var/log" "*.[0-9]" "Rotated logs"
cleanup_dir "/tmp" "*.log" "Temp log files"

# Clean journal logs older than threshold
echo ""
echo "--- Cleaning journal logs ---"
if command -v journalctl &>/dev/null; then
    if [ "${DRY_RUN}" = "true" ]; then
        echo "DRY RUN: Would vacuum journal to ${LOG_AGE_DAYS} days"
    else
        journalctl --vacuum-time="${LOG_AGE_DAYS}d" 2>/dev/null || true
    fi
fi

# Clean apt cache
echo ""
echo "--- Cleaning package cache ---"
if command -v apt-get &>/dev/null; then
    if [ "${DRY_RUN}" = "true" ]; then
        echo "DRY RUN: Would clean apt cache"
    else
        apt-get clean 2>/dev/null || true
    fi
fi

# Summary
echo ""
echo "=== Log Cleanup Complete ==="
DISK_AFTER=$(df -BM / | tail -1 | awk '{print $3}')
echo "Disk usage: ${DISK_BEFORE} → ${DISK_AFTER}"
echo "Total freed: $(numfmt --to=iec ${TOTAL_FREED})"
exit 0
