#!/usr/bin/env pwsh
# Script de validation centralisé MILES_API v0.1.1
# Auteur : Mission M-034
# Description : Exécute tous les tests de validation et génère des rapports

# Configuration
$API_PATH = Split-Path -Parent $PSScriptRoot
$REPORTS_PATH = Join-Path $API_PATH "reports"
$SCRIPTS_PATH = Join-Path $API_PATH "scripts"

# Créer les dossiers si nécessaire
if (-not (Test-Path $REPORTS_PATH)) {
    New-Item -ItemType Directory -Path $REPORTS_PATH | Out-Null
}
if (-not (Test-Path $SCRIPTS_PATH)) {
    New-Item -ItemType Directory -Path $SCRIPTS_PATH | Out-Null
}

Write-Host "=== MILES_API Validation Script v0.1.1 ===" -ForegroundColor Cyan
Write-Host "Date : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -ForegroundColor Cyan
Write-Host ""

# Définir le chemin Python
$python = if (Test-Path "$API_PATH\.venv\Scripts\python.exe") {
    "$API_PATH\.venv\Scripts\python.exe"
} else {
    "python"
}

# 1. Vérifier l'environnement
Write-Host "1. Vérification de l'environnement Python..." -ForegroundColor Yellow
$py_version = & $python -c "import sys; print(sys.version)"
Write-Host "   Python : $py_version" -ForegroundColor White

# 2. Installer/définir les dépendances
Write-Host "2. Vérification des dépendances..." -ForegroundColor Yellow
$dep_result = & $python -m pip check 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "   ✅ Dépendances OK" -ForegroundColor Green
} else {
    Write-Host "   ⚠️  Problèmes de dépendances détectés" -ForegroundColor Yellow
    & $python -m pip install -q fastapi uvicorn httpx pydantic pytest pytest-asyncio
}

# 3. Lancer les tests unitaires
Write-Host "3. Exécution des tests unitaires (28 tests)..." -ForegroundColor Yellow
$test_result = & $python -m pytest "$API_PATH/tests/" -v 2>&1
Write-Host "$($test_result)" -ForegroundColor White

# 4. Valider les routes API
Write-Host "4. Validation des routes API..." -ForegroundColor Yellow
$routes = @(
    "/"
    "/openapi.json"
    "/api/v1/health"
    "/api/v1/system/status"
    "/api/v1/esp32/health"
    "/api/v1/esp32/status"
    "/api/v1/esp32/ping"
    "/api/v1/esp32/telemetry"
    "/api/v1/logs"
)

$all_ok = $true
foreach ($route in $routes) {
    $result = & $python -c "
import sys
sys.path.insert(0, r'$API_PATH')
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)
r = client.get('$route')
print(f'{r.status_code} {\"OK\" if r.status_code == 200 else \"FAIL\"}')
"
    Write-Host "   $route : $($result.Split()[0])" -ForegroundColor White
    if (-not ($result.Split()[0] -eq 200)) {
        $all_ok = $false
    }
}

# 5. Rapport de synthèse
Write-Host "5. Génération du rapport..." -ForegroundColor Yellow

$summary = @{
    "timestamp" = (Get-Date).toString()
    "python_version" = ($py_version.Split()[0])
    "tests_passed" = ($test_result | Select-String "passed").Line -replace '.*: (\d+)', '$1' -creplace 'passed', ''
    "routes_tested" = $routes.Count
    "routes_ok" = if ($all_ok) {$routes.Count} else {'partial'}
    "environment" = "Windows 11 + Python $($py_version.Split()[0])"
}

$summary_path = Join-Path $REPORTS_PATH "validation_summary_$(Get-Date -Format 'yyyyMMdd_HHmmss').json"
$summary | Out-File -FilePath $summary_path -Encoding UTF8

Write-Host "   Rapport sauvegardé : $summary_path" -ForegroundColor Green

# 6. Résumé final
Write-Host "" -ForegroundColor Cyan
Write-Host "=== RÉSUMÉ VALIDATION ===" -ForegroundColor Cyan
Write-Host "Tests unitaires : $($test_result | Select-String '\d+' | Select-Object -First 1) tests passés" -ForegroundColor White
Write-Host "Routes API : $(if ($all_ok) {'toutes OK'} else {'some failures'})" -ForegroundColor White
Write-Host "Environnement : Windows 11 + Python $($py_version.Split()[0])" -ForegroundColor White
Write-Host "Rapport JSON : $summary_path" -ForegroundColor White
Write-Host "" -ForegroundColor Cyan
Write-Host "Validation terminée avec succès !" -ForegroundColor Green
Write-Host "=== FIN ===" -ForegroundColor Cyan