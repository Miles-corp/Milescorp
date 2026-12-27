# Construit le paquet autonome « Miles Updates » a donner au collegue.
# Cree un dossier pret a copier/envoyer et, avec -Zip, une archive .zip.
param(
    [string]$Destination = (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Miles Updates a donner'),
    [switch]$Zip
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$dest = [System.IO.Path]::GetFullPath($Destination)
if (Test-Path $dest) {
    if (-not (Test-Path (Join-Path $dest '.miles-updates-package'))) {
        throw "Le dossier existe deja et n'est pas un paquet Miles Updates genere : $dest"
    }
    Remove-Item -LiteralPath $dest -Recurse -Force
}
New-Item -ItemType Directory -Path $dest -Force | Out-Null
Set-Content -Path (Join-Path $dest '.miles-updates-package') -Value 'Miles Updates package' -Encoding ascii
foreach ($name in @('miles_updates_console.py', 'miles_iso_drop.py', 'miles_fast_upload.py', 'miles_tracking.py', 'miles_ui.py', 'miles_web_apps.py', 'miles_launcher.py', 'install-miles-updates.ps1', 'requirements-webui.txt')) {
    Copy-Item -LiteralPath (Join-Path $here $name) -Destination (Join-Path $dest $name)
}
Copy-Item -Path (Join-Path $here 'miles-updates-package\*') -Destination $dest -Force
$webui = Join-Path $dest 'webui'
New-Item -ItemType Directory -Path $webui -Force | Out-Null
foreach ($name in @('index.html', 'styles.css', 'app.js')) {
    Copy-Item -LiteralPath (Join-Path $here "webui\$name") -Destination (Join-Path $webui $name)
}
# Vidéo d'intro temporairement exclue du paquet (stabilité WebView2).
$assets = Join-Path $dest 'assets'
New-Item -ItemType Directory -Path $assets -Force | Out-Null
foreach ($name in @('miles-logo.ico', 'miles-logo-256.png', 'miles-logo-128.png', 'miles-logo-64.png', 'miles-logo-48.png', 'miles-logo-32.png', 'miles-logo-24.png')) {
    $sourceAsset = Join-Path $here "assets\$name"
    if (-not (Test-Path -LiteralPath $sourceAsset)) { throw "Asset manquant : $sourceAsset (lancer tools/build_miles_icons.py)" }
    Copy-Item -LiteralPath $sourceAsset -Destination (Join-Path $assets $name)
}
Write-Host "Paquet cree : $dest"
if ($Zip) {
    $zipPath = $dest.TrimEnd('\') + '.zip'
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
    Compress-Archive -Path (Join-Path $dest '*') -DestinationPath $zipPath -Force
    Write-Host "Archive creee : $zipPath"
}
