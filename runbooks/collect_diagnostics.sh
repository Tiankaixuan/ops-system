#!/usr/bin/env bash
# Runbook: Diagnostic Collection
# Collects system diagnostics for troubleshooting.
#
# Environment variables:
#   DEVICE          - target device name
#   INCIDENT_ID     - triggering incident ID
#   INCIDENT_TITLE  - incident title

set -euo pipefail

DEVICE="${DEVICE:-$(hostname)}"
OUTPUT_DIR="/tmp/diagnostics_${DEVICE}_$(date +%Y%m%d_%H%M%S)"

echo "=== Diagnostic Collection Runbook ==="
echo "Device: ${DEVICE}"
echo "Incident: ${INCIDENT_TITLE:-N/A}"
echo "Time: $(date -Iseconds)"
echo "Output: ${OUTPUT_DIR}"
echo ""

mkdir -p "${OUTPUT_DIR}"

# System overview
echo "--- System Overview ---"
uname -a > "${OUTPUT_DIR}/uname.txt"
uptime > "${OUTPUT_DIR}/uptime.txt"
date -Iseconds > "${OUTPUT_DIR}/timestamp.txt"

# CPU
echo "Collecting CPU info..."
cat /proc/cpuinfo > "${OUTPUT_DIR}/cpuinfo.txt" 2>/dev/null || true
top -bn1 | head -20 > "${OUTPUT_DIR}/top.txt" 2>/dev/null || true

# Memory
echo "Collecting memory info..."
free -h > "${OUTPUT_DIR}/memory.txt" 2>/dev/null || true
cat /proc/meminfo > "${OUTPUT_DIR}/meminfo.txt" 2>/dev/null || true

# Disk
echo "Collecting disk info..."
df -h > "${OUTPUT_DIR}/disk.txt" 2>/dev/null || true
du -sh /var/log/* 2>/dev/null | sort -rh | head -20 > "${OUTPUT_DIR}/log_sizes.txt" || true

# Network
echo "Collecting network info..."
ip addr > "${OUTPUT_DIR}/network.txt" 2>/dev/null || true
ss -tuln > "${OUTPUT_DIR}/listening_ports.txt" 2>/dev/null || true

# Processes
echo "Collecting process info..."
ps auxf > "${OUTPUT_DIR}/processes.txt" 2>/dev/null || true
ps aux --sort=-%mem | head -15 > "${OUTPUT_DIR}/top_memory_processes.txt" 2>/dev/null || true

# Recent system logs
echo "Collecting recent logs..."
journalctl --no-pager -n 500 > "${OUTPUT_DIR}/journal_recent.txt" 2>/dev/null || true
dmesg --time-format iso | tail -100 > "${OUTPUT_DIR}/dmesg_recent.txt" 2>/dev/null || true

# Summary
echo ""
echo "=== Diagnostic Collection Complete ==="
echo "Files collected:"
ls -la "${OUTPUT_DIR}/"
echo ""
echo "Disk usage:"
du -sh "${OUTPUT_DIR}"
exit 0
