#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
#  simulate_failure.sh — Kill NGINX and watch the self-healing loop
#  Usage: bash scripts/simulate_failure.sh [--bare-metal]
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail

DOCKER_MODE=true
[[ "${1:-}" == "--bare-metal" ]] && DOCKER_MODE=false

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${BLUE}[$(date '+%T')]${NC} $*"; }
ok()   { echo -e "${GREEN}[$(date '+%T')] ✓${NC} $*"; }
warn() { echo -e "${YELLOW}[$(date '+%T')] ⚠${NC} $*"; }
err()  { echo -e "${RED}[$(date '+%T')] ✗${NC} $*"; }

echo ""
echo "════════════════════════════════════════════════════"
echo "  Self-Healing Infrastructure — Failure Simulation"
echo "════════════════════════════════════════════════════"
echo ""

# ── Pre-check: stack must be running ─────────────────────────────────────────
if $DOCKER_MODE; then
  if ! docker ps --format '{{.Names}}' | grep -q '^nginx$'; then
    err "NGINX container not running. Start with: docker compose up -d"
    exit 1
  fi
fi

log "Step 1: Verify NGINX is healthy BEFORE failure..."
if $DOCKER_MODE; then
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost/health || echo "000")
else
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost/health || echo "000")
fi

if [[ "$STATUS" == "200" ]]; then
  ok "NGINX responding → HTTP $STATUS"
else
  warn "NGINX pre-check returned HTTP $STATUS (may already be down)"
fi

# ── Kill NGINX ────────────────────────────────────────────────────────────────
log "Step 2: Simulating NGINX FAILURE..."
if $DOCKER_MODE; then
  docker stop nginx
  ok "Container 'nginx' stopped"
else
  sudo systemctl stop nginx
  ok "NGINX systemd service stopped"
fi

# ── Confirm it's down ─────────────────────────────────────────────────────────
log "Step 3: Confirming NGINX is unreachable..."
for i in $(seq 1 3); do
  sleep 2
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 http://localhost/health 2>/dev/null || echo "000")
  if [[ "$STATUS" == "000" ]] || [[ "$STATUS" == "502" ]]; then
    ok "NGINX is DOWN (HTTP: $STATUS)"
    break
  fi
  warn "Still getting HTTP $STATUS — waiting..."
done

echo ""
echo "┌─────────────────────────────────────────────────────────────┐"
echo "│  NGINX is now DOWN. Prometheus will detect this in ~30s.   │"
echo "│  Alertmanager fires → Webhook → Ansible auto-restarts it.  │"
echo "└─────────────────────────────────────────────────────────────┘"
echo ""

# ── Watch for recovery ────────────────────────────────────────────────────────
log "Step 4: Waiting for auto-heal to kick in (max 3 minutes)..."
HEALED=false
for i in $(seq 1 36); do
  sleep 5
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 http://localhost/health 2>/dev/null || echo "000")
  ELAPSED=$((i * 5))
  printf "\r  [%3ds] Probing /health... HTTP %s" "$ELAPSED" "$STATUS"
  if [[ "$STATUS" == "200" ]]; then
    HEALED=true
    break
  fi
done

echo ""
echo ""

if $HEALED; then
  ok "═══════════════════════════════════════════════════════"
  ok "  AUTO-HEAL SUCCEEDED after ~${ELAPSED}s"
  ok "  NGINX is back → HTTP 200 ✓"
  ok "═══════════════════════════════════════════════════════"
else
  err "NGINX did not recover within 3 minutes."
  err "Check: docker logs alertmanager | docker logs webhook-server"
fi

echo ""
log "Tip: View audit log with:"
if $DOCKER_MODE; then
  echo "  docker exec webhook-server cat /var/log/self-healing/heal_audit.log"
else
  echo "  cat /var/log/self-healing/heal_audit.log"
fi
