#!/usr/bin/env pwsh
# ============================================================
# start.ps1 — One-command Vibe stack launcher (Windows / PowerShell)
# ============================================================
# Usage:
#   .\start.ps1              — full build + start
#   .\start.ps1 -NoBuild     — start with cached images (faster)
#   .\start.ps1 -Reset       — wipe data volumes + rebuild
#   .\start.ps1 -Service ai-service  — rebuild only one service
#
# Prerequisites:
#   - Docker Desktop running
#   - Git LFS installed (auto-pulls model weights)
#
# After starting:
#   Gateway API: http://localhost:8000
#   API docs:    http://localhost:8001/docs
# ============================================================

param(
    [switch]$NoBuild,
    [switch]$Reset,
    [string]$Service = ""
)

$ErrorActionPreference = "Stop"

function Write-Info    { param($msg) Write-Host "[vibe] $msg" -ForegroundColor Cyan }
function Write-OK      { param($msg) Write-Host "[OK]   $msg" -ForegroundColor Green }
function Write-Warn    { param($msg) Write-Host "[!]    $msg" -ForegroundColor Yellow }
function Write-Fail    { param($msg) Write-Host "[FAIL] $msg" -ForegroundColor Red }
function Write-Header  { param($msg) Write-Host "`n=== $msg ===" -ForegroundColor White }

Write-Header "Vibe — Fashion Battle Platform"

# ── Check Docker ──────────────────────────────────────────────────────────────
Write-Info "Checking Docker..."
try {
    docker info 2>$null | Out-Null
    Write-OK "Docker is running"
} catch {
    Write-Fail "Docker is not running. Start Docker Desktop and try again."
    exit 1
}

# ── Check .env ────────────────────────────────────────────────────────────────
if (-not (Test-Path ".env")) {
    Write-Warn ".env not found — copying .env.example (using dev defaults)"
    Copy-Item ".env.example" ".env"
}

# ── Check Git LFS model weights ───────────────────────────────────────────────
Write-Info "Checking model weights..."
$modelsNeeded = @(
    "models\item_set_style_fit_cross_negative_v1\best_model.pt",
    "models\item_fit_experiments_v2\exp03_intrusion_pw2_itemcount\best_model.pt"
)
$missingModels = $false
foreach ($m in $modelsNeeded) {
    if (-not (Test-Path $m) -or (Get-Item $m).Length -lt 100000) {
        Write-Warn "Missing: $m"
        $missingModels = $true
    }
}

if ($missingModels) {
    Write-Info "Pulling model weights from Git LFS..."
    git lfs pull --include="models/item_set_style_fit_cross_negative_v1/best_model.pt"
    git lfs pull --include="models/item_fit_experiments_v2/exp03_intrusion_pw2_itemcount/best_model.pt"
    git lfs pull --include="models/item_set_style_fit_intrusion_negative_v1/best_model.pt"
    git lfs pull --include="models/vibe_classifier_grouped_fashionsiglip_v1/best_model.pt"
    Write-OK "Model weights ready"
} else {
    Write-OK "Model weights present"
}

# ── Start services ────────────────────────────────────────────────────────────
Write-Header "Starting services"

if ($Reset) {
    Write-Warn "Reset flag set — removing all data volumes..."
    docker compose down -v 2>$null
}

if ($Service -ne "") {
    # Single service rebuild
    Write-Info "Rebuilding $Service..."
    docker compose build $Service
    docker compose up -d --force-recreate $Service
    Write-Info "Restarting gateway to refresh upstream DNS..."
    docker compose restart gateway
} elseif ($NoBuild) {
    Write-Info "Starting with cached images..."
    docker compose up -d
} else {
    Write-Info "Building images and starting (first run takes ~2 min)..."
    docker compose up --build -d
}

# ── Wait for health ───────────────────────────────────────────────────────────
Write-Header "Waiting for gateway health"

$timeout = 120
$elapsed = 0
$healthy = $false

while ($elapsed -lt $timeout) {
    Start-Sleep 5
    $elapsed += 5
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 3
        $data = $r.Content | ConvertFrom-Json
        if ($data.status -eq "ok") {
            $healthy = $true
            break
        }
        Write-Host "  [${elapsed}s] gateway: $($data.status)..." -NoNewline
        Write-Host "`r" -NoNewline
    } catch {
        Write-Host "  [${elapsed}s] gateway: starting..." -NoNewline
        Write-Host "`r" -NoNewline
    }
}

Write-Host ""

if (-not $healthy) {
    Write-Fail "Gateway not healthy after ${timeout}s. Check logs: docker compose logs -f"
    exit 1
}
Write-OK "Gateway is up!"

# ── Service health summary ────────────────────────────────────────────────────
Write-Header "Service status"

$services = @{
    8000 = "gateway"
    8001 = "user-service"
    8002 = "content-service"
    8003 = "league-service"
    8004 = "ai-service"
}

$allOk = $true
foreach ($port in @(8000, 8001, 8002, 8003, 8004)) {
    $name = $services[$port]
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:$port/health" -UseBasicParsing -TimeoutSec 5
        $data = $r.Content | ConvertFrom-Json
        $status = $data.status
        $db = if ($data.db) { $data.db } else { "N/A" }
        if ($status -in @("ok", "degraded")) {
            Write-OK "  :$port $name  (status=$status, db=$db)"
        } else {
            Write-Fail "  :$port $name  (status=$status)"
            $allOk = $false
        }
    } catch {
        Write-Fail "  :$port $name  (unreachable)"
        $allOk = $false
    }
}

# ── Done ──────────────────────────────────────────────────────────────────────
Write-Host ""
if ($allOk) {
    Write-Host "All services are running!" -ForegroundColor Green -NoNewline
    Write-Host ""
} else {
    Write-Warn "Some services may still be starting. Check: docker compose logs -f"
}

Write-Host ""
Write-Host "  API Gateway:  " -NoNewline; Write-Host "http://localhost:8000" -ForegroundColor Cyan
Write-Host "  API Docs:     " -NoNewline; Write-Host "http://localhost:8001/docs" -ForegroundColor Cyan
Write-Host "                http://localhost:8002/docs"
Write-Host "                http://localhost:8003/docs"
Write-Host "                http://localhost:8004/docs"
Write-Host ""
Write-Host "  Mobile app:   cd vibe-app; npm install; npx expo start"
Write-Host "  Tests:        pytest tests/ -v"
Write-Host "  Stop:         docker compose down"
Write-Host ""
