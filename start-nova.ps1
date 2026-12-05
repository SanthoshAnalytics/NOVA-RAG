<#
  NOVA one-click launcher for Windows.
  Run from the NOVA folder:   powershell -ExecutionPolicy Bypass -File .\start-nova.ps1
  First run installs everything (several minutes). Later runs just start NOVA.
#>
$ErrorActionPreference = "Continue"
$root = $PSScriptRoot
$be = Join-Path $root "backend"
$fe = Join-Path $root "frontend"
$venvPy = Join-Path $be ".venv\Scripts\python.exe"

function Stop-WithMessage($msg) {
    Write-Host ""
    Write-Host $msg -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

# --- 1. Python 3.11 - 3.13 (newer versions have no packages for PyTorch/ChromaDB yet) ---
$verText = (& python --version 2>&1) | Out-String
if ($verText -notmatch "Python (\d+)\.(\d+)") {
    Stop-WithMessage "Python was not found. Install Python 3.12 from https://www.python.org/downloads/ and tick 'Add python.exe to PATH', then run this again."
}
$major = [int]$Matches[1]; $minor = [int]$Matches[2]
if ($major -ne 3 -or $minor -lt 11 -or $minor -gt 13) {
    Stop-WithMessage "You have Python $major.$minor. NOVA needs Python 3.11, 3.12 or 3.13. Install Python 3.12 from https://www.python.org/downloads/ and run this again."
}

# --- 2. Node.js ---
$nodeText = (& node --version 2>&1) | Out-String
if ($nodeText -notmatch "v(\d+)\.") {
    Stop-WithMessage "Node.js was not found. Install the LTS version from https://nodejs.org/ and run this again."
}

# --- 3. Backend environment and packages ---
if (-not (Test-Path $venvPy)) {
    Write-Host "Creating the Python environment (one time)..." -ForegroundColor Cyan
    & python -m venv (Join-Path $be ".venv")
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPy)) { Stop-WithMessage "Could not create the Python environment." }
}
& $venvPy -c "import fastapi, chromadb, sentence_transformers, pypdf" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing backend packages (one time, a few minutes, large download)..." -ForegroundColor Cyan
    & $venvPy -m pip install --upgrade pip
    & $venvPy -m pip install -r (Join-Path $be "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage "Installing the backend packages failed. Scroll up to read the first red error, then ask for help with that message." }
}
if (-not (Test-Path (Join-Path $be ".env"))) {
    Copy-Item (Join-Path $be ".env.example") (Join-Path $be ".env")
    Write-Host "Created backend\.env. Run .\configure-llm.ps1 later to add a free AI key." -ForegroundColor Yellow
}

# --- 4. Frontend packages ---
if (-not (Test-Path (Join-Path $fe "node_modules"))) {
    Write-Host "Installing frontend packages (one time)..." -ForegroundColor Cyan
    Push-Location $fe
    & npm install
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Stop-WithMessage "Installing the frontend packages failed. Scroll up to read the first red error." }
}

# --- 5. Start both servers in their own windows ---
Write-Host "Starting NOVA..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$be'; Write-Host 'NOVA backend (keep this window open)' -ForegroundColor Green; & '$venvPy' -m uvicorn app.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$fe'; Write-Host 'NOVA frontend (keep this window open)' -ForegroundColor Green; npm run dev"

# --- 6. Wait for the backend, then open the browser ---
$up = $false
for ($i = 0; $i -lt 60; $i++) {
    try { Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 2 | Out-Null; $up = $true; break } catch { Start-Sleep -Seconds 2 }
}
if ($up) {
    Write-Host "Backend is running." -ForegroundColor Green
} else {
    Write-Host "The backend did not answer yet. Look at the 'NOVA backend' window for red error text." -ForegroundColor Yellow
}
Start-Sleep -Seconds 2
Start-Process "http://localhost:5173"
