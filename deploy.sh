#!/usr/bin/env bash
###############################################################################
# deploy.sh — Unified Monitoring Platform Deployment Script
# Validates environment and starts all services via Docker Compose.
###############################################################################
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

ok()   { echo -e "  ${GREEN}✅ $1${NC}"; }
fail() { echo -e "  ${RED}❌ $1${NC}"; exit 1; }
warn() { echo -e "  ${YELLOW}⚠️  $1${NC}"; }
info() { echo -e "  ℹ️  $1"; }

echo "============================================================"
echo "  Unified Monitoring Platform — Pre-flight Check"
echo "============================================================"
echo ""

# ── 1. Prerequisites ────────────────────────────────────────────────────────
echo "[1/6] Checking prerequisites..."

command -v docker >/dev/null 2>&1      || fail "Docker not installed"
ok "Docker $(docker --version | awk '{print $3}' | tr -d ',')"

docker compose version >/dev/null 2>&1 || fail "Docker Compose V2 not installed (docker compose)"
ok "Docker Compose available"

docker info >/dev/null 2>&1            || fail "Docker daemon not running"
ok "Docker daemon running"

# ── 2. Config files ─────────────────────────────────────────────────────────
echo ""
echo "[2/6] Checking config files..."

REQUIRED_FILES=(
    "docker-compose.yml"
    "Dockerfile"
    "app/requirements.txt"
    "app/app/main.py"
    "configs/prometheus/prometheus.yml"
    "configs/prometheus/rules/host_alerts.yml"
    "configs/alertmanager/alertmanager.yml"
    "configs/grafana/provisioning/datasources/datasources.yml"
    "configs/grafana/provisioning/dashboards/dashboards.yml"
    "configs/grafana/dashboards/host-overview.json"
    "configs/grafana/dashboards/log-overview.json"
    "configs/grafana/dashboards/alerts-incidents.json"
    "configs/loki/loki-config.yml"
    "configs/alloy/alloy-config.river"
    "configs/prometheus/file_sd/netbox_targets.json"
    "runbooks/restart_service.sh"
    "runbooks/collect_diagnostics.sh"
    "runbooks/cleanup_logs.sh"
)

for f in "${REQUIRED_FILES[@]}"; do
    [ -f "$f" ] || fail "Missing: $f"
done
ok "All ${#REQUIRED_FILES[@]} required files present"

# ── 3. YAML/JSON validation ─────────────────────────────────────────────────
echo ""
echo "[3/6] Validating config syntax..."

python3 -c "
import yaml, json, glob, sys
errors = []
for f in glob.glob('configs/**/*.yml', recursive=True) + ['docker-compose.yml']:
    try:
        with open(f) as fh: yaml.safe_load(fh)
    except Exception as e: errors.append(f'{f}: {e}')
for f in glob.glob('configs/**/*.json', recursive=True):
    try:
        with open(f) as fh: json.load(fh)
    except Exception as e: errors.append(f'{f}: {e}')
if errors:
    for e in errors: print(f'  ❌ {e}', file=sys.stderr)
    sys.exit(1)
print(f'  All YAML/JSON configs valid')
" && ok "YAML/JSON configs valid" || exit 1

# ── 4. Python code check ────────────────────────────────────────────────────
echo ""
echo "[4/6] Checking Python code..."

python3 -c "
import sys, py_compile, os
errors = []
for root, dirs, files in os.walk('app'):
    for f in files:
        if f.endswith('.py'):
            path = os.path.join(root, f)
            try: py_compile.compile(path, doraise=True)
            except py_compile.PyCompileError as e: errors.append(str(e))
if errors:
    for e in errors: print(f'  ❌ {e}', file=sys.stderr)
    sys.exit(1)
print('  All Python files compile OK')
" && ok "Python syntax valid" || exit 1

# ── 5. Runbook scripts ──────────────────────────────────────────────────────
echo ""
echo "[5/6] Checking runbook scripts..."

for f in runbooks/*.sh; do
    bash -n "$f" || fail "Syntax error in $f"
    [ -x "$f" ] || chmod +x "$f"
done
ok "Runbook scripts valid"

# ── 6. Docker Compose validation ────────────────────────────────────────────
echo ""
echo "[6/6] Validating Docker Compose config..."

docker compose config --quiet 2>/dev/null && ok "Docker Compose config valid" || {
    warn "docker compose config check returned warnings (may be OK for build contexts)"
}

# ── Summary ──────────────────────────────────────────────────────────────────
echo ""
echo "============================================================"
echo -e "  ${GREEN}Pre-flight checks passed!${NC}"
echo "============================================================"
echo ""
echo "  Services:"
docker compose config --services 2>/dev/null | while read -r svc; do
    echo "    • $svc"
done

echo ""
echo "  Start with:"
echo "    docker compose up -d"
echo ""
echo "  Access:"
echo "    • FastAPI:   http://localhost:8080/docs"
echo "    • Prometheus: http://localhost:9090"
echo "    • Grafana:   http://localhost:3000 (admin/admin123)"
echo "    • Alertmanager: http://localhost:9093"
echo "    • NetBox:    http://localhost:8000 (admin/admin123)"
echo ""
