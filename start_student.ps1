$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Fail($message) {
  Write-Host ""
  Write-Host $message -ForegroundColor Red
  Write-Host ""
  exit 1
}

function Info($message) {
  Write-Host $message -ForegroundColor Cyan
}

Info "Checking Python..."
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
  Fail "Python was not found. Please activate your conda/venv environment, then run this script again."
}

Info "Checking project files..."
if (-not (Test-Path "requirements.txt")) { Fail "requirements.txt not found. Please run this script from the project root." }
if (-not (Test-Path "app\main.py")) { Fail "app\main.py not found. Please run this script from the project root." }

Info "Checking dependencies..."
python -c "import fastapi, uvicorn, httpx, pydantic, dotenv, pptx, pypdf, multipart" 2>$null
if ($LASTEXITCODE -ne 0) {
  Fail "Required Python packages are missing. Run: pip install -r requirements.txt"
}

Info "Checking port 8000..."
$portInUse = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
if ($portInUse) {
  Fail "Port 8000 is already in use. Stop the existing service or run uvicorn manually with another port."
}

Info "Ensuring local folders..."
New-Item -ItemType Directory -Force -Path "knowledge\slides" | Out-Null
New-Item -ItemType Directory -Force -Path "knowledge\reference" | Out-Null
New-Item -ItemType Directory -Force -Path "data" | Out-Null
New-Item -ItemType Directory -Force -Path "storage" | Out-Null

$url = "http://127.0.0.1:8000/setup"
Info "Starting local course AI tutor..."
Start-Job -ScriptBlock {
  param($TargetUrl)
  Start-Sleep -Seconds 2
  Start-Process $TargetUrl
} -ArgumentList $url | Out-Null
uvicorn app.main:app --host 127.0.0.1 --port 8000
