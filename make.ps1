# Windows equivalent of the Makefile:  .\make.ps1 dev | test | test-unit | test-e2e | seed | data | cache | build | setup
param([Parameter(Position = 0)][string]$Target = "help")
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
function Invoke-In($dir, [scriptblock]$block) { Push-Location (Join-Path $Root $dir); try { & $block } finally { Pop-Location } }
switch ($Target) {
  "setup" {
    python -m venv (Join-Path $Root ".venv")
    & (Join-Path $Root ".venv\Scripts\python.exe") -m pip install -r (Join-Path $Root "backend\requirements-dev.txt")
    Invoke-In "frontend" { npm ci; npx playwright install chromium }
  }
  "dev"       { & $Py (Join-Path $Root "scripts\dev.py") }
  "test-unit" { Invoke-In "backend" { & $Py -m pytest; if ($LASTEXITCODE) { exit $LASTEXITCODE } } }
  "build"     { Invoke-In "frontend" { npm run build } }
  "test-e2e"  { Invoke-In "frontend" { npm run build; npx playwright test; if ($LASTEXITCODE) { exit $LASTEXITCODE } } }
  "test"      { & $PSCommandPath test-unit; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & $PSCommandPath test-e2e }
  "seed"      { Invoke-In "backend" { & $Py -m app.seed } }
  "data" {
    & $Py data\generators\make_seed.py; & $Py data\generators\make_invoices.py
    & $Py data\generators\make_scans.py; & $Py data\generators\make_cache.py --bootstrap
  }
  "cache"     { & $Py (Join-Path $Root "data\generators\make_cache.py") --live }
  default     { "Targets: setup, dev, test, test-unit, test-e2e, seed, data, cache, build" }
}
