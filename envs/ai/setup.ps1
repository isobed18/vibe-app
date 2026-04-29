# ═══════════════════════════════════════════════════════════════
# VIBE-AI Environment Setup (Windows PowerShell + Conda)
# ═══════════════════════════════════════════════════════════════
# Run from project root: .\envs\ai\setup.ps1
# Prerequisites: Anaconda/Miniconda installed
# ═══════════════════════════════════════════════════════════════

Write-Host "═══════════════════════════════════════" -ForegroundColor Magenta
Write-Host "  VIBE-AI Environment Setup" -ForegroundColor Magenta
Write-Host "═══════════════════════════════════════" -ForegroundColor Magenta

$PROJECT_ROOT = (Get-Item $PSScriptRoot).Parent.Parent.FullName
$ENV_NAME = "vibe-ai"

# 1. Create conda env
Write-Host "`n[1/5] Creating conda environment '$ENV_NAME' (Python 3.11)..." -ForegroundColor Yellow
conda create -n $ENV_NAME python=3.11 -y

# 2. Activate
Write-Host "[2/5] Activating conda env..." -ForegroundColor Yellow
conda activate $ENV_NAME

# 3. Install PyTorch with CUDA (RTX 3090 → CUDA 12.x)
Write-Host "[3/5] Installing PyTorch + CUDA 12.4..." -ForegroundColor Yellow
conda install pytorch torchvision torchaudio pytorch-cuda=12.4 -c pytorch -c nvidia -y

# 4. Install pip dependencies
Write-Host "[4/5] Installing VIBE-AI pip dependencies..." -ForegroundColor Yellow
pip install -r "$PROJECT_ROOT\envs\ai\requirements.txt"

# 5. Install Playwright browsers
Write-Host "[5/5] Installing Playwright Chromium browser..." -ForegroundColor Yellow
playwright install chromium

Write-Host "`n═══════════════════════════════════════" -ForegroundColor Green
Write-Host "  VIBE-AI Environment Ready!" -ForegroundColor Green
Write-Host "  Activate: conda activate vibe-ai" -ForegroundColor Green
Write-Host "═══════════════════════════════════════" -ForegroundColor Green
