# ═══════════════════════════════════════════════════════════════
# VIBE-SOCIAL Environment Setup (Windows PowerShell)
# ═══════════════════════════════════════════════════════════════
# Run from project root: .\envs\social\setup.ps1
# ═══════════════════════════════════════════════════════════════

Write-Host "═══════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  VIBE-SOCIAL Environment Setup" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════" -ForegroundColor Cyan

$PROJECT_ROOT = (Get-Item $PSScriptRoot).Parent.Parent.FullName
$VENV_PATH = "$PROJECT_ROOT\envs\social\.venv"

# 1. Create venv
Write-Host "`n[1/4] Creating Python venv at $VENV_PATH..." -ForegroundColor Yellow
python -m venv $VENV_PATH

# 2. Activate
Write-Host "[2/4] Activating venv..." -ForegroundColor Yellow
& "$VENV_PATH\Scripts\Activate.ps1"

# 3. Upgrade pip
Write-Host "[3/4] Upgrading pip..." -ForegroundColor Yellow
python -m pip install --upgrade pip

# 4. Install dependencies
Write-Host "[4/4] Installing VIBE-SOCIAL dependencies..." -ForegroundColor Yellow
pip install -r "$PROJECT_ROOT\envs\social\requirements.txt"

Write-Host "`n═══════════════════════════════════════" -ForegroundColor Green
Write-Host "  VIBE-SOCIAL Environment Ready!" -ForegroundColor Green
Write-Host "  Activate: envs\social\.venv\Scripts\activate" -ForegroundColor Green
Write-Host "═══════════════════════════════════════" -ForegroundColor Green
