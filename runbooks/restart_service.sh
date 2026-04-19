#!/usr/bin/env bash
# Runbook: Service Restart
# Restarts a systemd service on the affected device.
#
# Environment variables (injected by runbook engine):
#   DEVICE         - target device name
#   SERVICE_NAME   - service to restart (from incident context)
#   INCIDENT_ID    - triggering incident ID

set -euo pipefail

SERVICE="${SERVICE_NAME:-${1:-nginx}}"
DEVICE="${DEVICE:-localhost}"

echo "=== Service Restart Runbook ==="
echo "Device: ${DEVICE}"
echo "Service: ${SERVICE}"
echo "Time: $(date -Iseconds)"

if [ "${DEVICE}" != "localhost" ] && [ "${DEVICE}" != "$(hostname)" ]; then
    echo "Remote restart not implemented in prototype — skipping remote device ${DEVICE}"
    exit 0
fi

# Check if service exists
if ! systemctl list-units --type=service --all | grep -q "${SERVICE}.service"; then
    echo "ERROR: Service ${SERVICE} not found"
    exit 1
fi

# Restart the service
echo "Restarting ${SERVICE}..."
systemctl restart "${SERVICE}"

# Wait and verify
sleep 2
if systemctl is-active --quiet "${SERVICE}"; then
    echo "SUCCESS: ${SERVICE} is now active"
    systemctl status "${SERVICE}" --no-pager -l
    exit 0
else
    echo "FAILED: ${SERVICE} failed to start"
    systemctl status "${SERVICE}" --no-pager -l
    exit 1
fi
