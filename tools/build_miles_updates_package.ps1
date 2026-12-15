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
foreach ($name in @('miles_updates_console.py', 'install-miles-updates.ps1', 'miles-iso-drop.ico')) {
    Copy-Item -LiteralPath (Join-Path $here $name) -Destination (Join-Path $dest $name)
}
Copy-Item -Path (Join-Path $here 'miles-updates-package\*') -Destination $dest -Force
Write-Host "Paquet cree : $dest"
if ($Zip) {
    $zipPath = $dest.TrimEnd('\') + '.zip'
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
    Compress-Archive -Path (Join-Path $dest '*') -DestinationPath $zipPath -Force
    Write-Host "Archive creee : $zipPath"
}
