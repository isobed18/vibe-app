#!/usr/bin/env bash
# ============================================================
# start.sh — One-command Vibe stack launcher (Linux / Mac / WSL)
# ============================================================
# Usage:
#   chmod +x start.sh
#   ./start.sh            — full build + start
#   ./start.sh --no-build — start with cached images (faster)
#   ./start.sh --reset    — wipe data volumes + rebuild
#
# Prerequisites:
#   - Docker Desktop (or Docker Engine) running
#   - Git LFS installed: git lfs pull  (to get model weights)
#
# After starting:
#   Gateway API: http://localhost:8000
#   API docs:    http://localhost:8001/docs  (user-service)
#                http://localhost:8002/docs  (content-service)
#                http://localhost:8003/docs  (league-service)
#                http://localhost:8004/docs  (ai-service)
# ============================================================

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

info()    { echo -e "${CYAN}[vibe]${NC} $*"; }
success() { echo -e "${GREEN}[✓]${NC} $*"; }
warn()    { echo -e "${YELLOW}[!]${NC} $*"; }
error()   { echo -e "${RED}[✗]${NC} $*"; }
header()  { echo -e "\n${BOLD}$*${NC}"; }

# ── Parse flags ──────────────────────────────────────────────────────────────
NO_BUILD=0
RESET=0
for arg in "$@"; do
  case "$arg" in
    --no-build) NO_BUILD=1 ;;
    --reset)    RESET=1 ;;
    --help|-h)
      grep "^#" "$0" | head -20 | sed 's/^# \?//'
      exit 0
      ;;
  esac
done

header "=== Vibe — Fashion Battle Platform ==="

# ── Check prerequisites ───────────────────────────────────────────────────────
info "Checking prerequisites..."

if ! command -v docker &>/dev/null; then
  error "Docker not found. Install Docker Desktop: https://docs.docker.com/get-docker/"
  exit 1
fi

if ! docker info &>/dev/null; then
  error "Docker daemon is not running. Start Docker Desktop and try again."
  exit 1
fi

success "Docker is running"

# ── Check .env ────────────────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
  warn ".env not found — copying .env.example (using development defaults)"
  cp .env.example .env
fi

# ── Check Git LFS models ──────────────────────────────────────────────────────
info "Checking model weights..."
MISSING_MODELS=0
for model_path in \
  "models/item_set_style_fit_cross_negative_v1/best_model.pt" \
  "models/item_fit_experiments_v2/exp03_intrusion_pw2_itemcount/best_model.pt"
do
  if [ ! -f "$model_path" ] || [ "$(wc -c < "$model_path")" -lt 100000 ]; then
    warn "Missing or incomplete: $model_path"
    MISSING_MODELS=1
  fi
done

if [ "$MISSING_MODELS" -eq 1 ]; then
  info "Pulling model weights from Git LFS..."
  git lfs pull --include="models/item_set_style_fit_cross_negative_v1/best_model.pt" \
               --include="models/item_fit_experiments_v2/exp03_intrusion_pw2_itemcount/best_model.pt" \
               --include="models/item_set_style_fit_intrusion_negative_v1/best_model.pt" \
               --include="models/vibe_classifier_grouped_fashionsiglip_v1/best_model.pt"
  success "Model weights ready"
else
  success "Model weights present"
fi

# ── Start services ────────────────────────────────────────────────────────────
header "Starting services..."

if [ "$RESET" -eq 1 ]; then
  warn "Reset flag set — removing all data volumes..."
  docker compose down -v 2>/dev/null || true
fi

if [ "$NO_BUILD" -eq 1 ]; then
  info "Starting with cached images..."
  docker compose up -d
else
  info "Building images and starting (first run takes ~2 min)..."
  docker compose up --build -d
fi

# ── Wait for health ───────────────────────────────────────────────────────────
header "Waiting for services to be healthy..."

TIMEOUT=120
ELAPSED=0
HEALTHY=0

while [ "$ELAPSED" -lt "$TIMEOUT" ]; do
  sleep 5
  ELAPSED=$((ELAPSED + 5))

  STATUS=$(curl -sf http://localhost:8000/health 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','?'))" 2>/dev/null || echo "down")

  if [ "$STATUS" = "ok" ]; then
    HEALTHY=1
    break
  fi

  echo -n "  [${ELAPSED}s] gateway: ${STATUS}..."$'\r'
done

echo ""

if [ "$HEALTHY" -eq 0 ]; then
  error "Gateway not healthy after ${TIMEOUT}s. Check logs: docker compose logs -f"
  exit 1
fi

success "Gateway is up!"

# ── Service health summary ────────────────────────────────────────────────────
header "Service status:"

declare -A SERVICES=(
  [8000]="gateway"
  [8001]="user-service"
  [8002]="content-service"
  [8003]="league-service"
  [8004]="ai-service"
)

ALL_OK=1
for port in 8000 8001 8002 8003 8004; do
  name="${SERVICES[$port]}"
  result=$(curl -sf "http://localhost:$port/health" 2>/dev/null || echo '{"status":"DOWN","db":"?"}')
  status=$(echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status','?'))" 2>/dev/null || echo "?")
  db=$(echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('db','N/A'))" 2>/dev/null || echo "?")

  if [ "$status" = "ok" ] || [ "$status" = "degraded" ]; then
    success "  :$port $name  (status=$status, db=$db)"
  else
    error "  :$port $name  (status=$status)"
    ALL_OK=0
  fi
done

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
if [ "$ALL_OK" -eq 1 ]; then
  echo -e "${GREEN}${BOLD}All services are running!${NC}"
else
  warn "Some services may still be starting. Run: docker compose logs -f"
fi

echo ""
echo -e "  ${BOLD}API Gateway:${NC}   http://localhost:8000"
echo -e "  ${BOLD}API Docs:${NC}      http://localhost:8001/docs  (user-service)"
echo -e "                 http://localhost:8002/docs  (content-service)"
echo -e "                 http://localhost:8003/docs  (league-service)"
echo -e "                 http://localhost:8004/docs  (ai-service)"
echo ""
echo -e "  ${BOLD}Mobile app:${NC}    cd vibe-app && npm install && npx expo start"
echo -e "  ${BOLD}Tests:${NC}         make test"
echo -e "  ${BOLD}Stop:${NC}          docker compose down"
echo ""
