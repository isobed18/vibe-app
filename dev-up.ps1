#!/usr/bin/env pwsh
# dev-up.ps1 — Rebuild, restart all services, fix gateway upstream DNS
# Usage: .\dev-up.ps1
#        .\dev-up.ps1 -Service ai-service   (rebuild only one service)

param([string]$Service = "")

if ($Service) {
    Write-Host "Rebuilding $Service..." -ForegroundColor Cyan
    docker compose build $Service
    docker compose up -d --force-recreate $Service
} else {
    Write-Host "Rebuilding all services..." -ForegroundColor Cyan
    docker compose up --build -d
}

Write-Host "Waiting for services to be healthy..." -ForegroundColor Yellow
Start-Sleep 10

# Gateway sometimes caches old upstream IPs after service recreate — always restart it
Write-Host "Restarting gateway to refresh upstream DNS..." -ForegroundColor Yellow
docker compose restart gateway
Start-Sleep 3

# Quick health check
Write-Host "`nHealth check:" -ForegroundColor Green
try {
    $r = Invoke-WebRequest -Uri "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 5
    Write-Host "  Gateway: OK ($($r.StatusCode))" -ForegroundColor Green
} catch {
    Write-Host "  Gateway: FAIL - $_" -ForegroundColor Red
}

try {
    $r = Invoke-WebRequest -Uri "http://localhost:8000/auth/health" -UseBasicParsing -TimeoutSec 5
    Write-Host "  User service: OK" -ForegroundColor Green
} catch {
    # Try login instead
    $body = '{"email":"ishak@example.com","password":"Demo1234!"}'
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:8000/auth/login" -Method POST -Body $body -ContentType "application/json" -UseBasicParsing -TimeoutSec 5
        Write-Host "  User service: OK (login works)" -ForegroundColor Green
    } catch {
        Write-Host "  User service: FAIL - $_" -ForegroundColor Red
    }
}

docker compose ps --format "table {{.Name}}`t{{.Status}}"
Write-Host "`nDone!" -ForegroundColor Green
