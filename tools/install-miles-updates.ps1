# Installe le raccourci bureau « Miles Updates » sur ce PC Windows.
# Fonctionne dans le depot (tools\install-miles-updates.ps1) ou dans le paquet
# autonome (fichiers cote a cote, avec « Installer Miles Updates.cmd »).
# Les fichiers de l'application sont copies dans un dossier stable
# (%LOCALAPPDATA%\MilesUpdates\app) pour que le raccourci reste valable meme si
# le dossier d'installation d'origine (Telechargements, Bureau, cle USB) bouge.
$ErrorActionPreference = 'Stop'

function Invoke-PythonQuiet {
    param([string]$PythonExe, [string[]]$PythonArgs)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $PythonExe @PythonArgs *> $null
        return $LASTEXITCODE
    } catch {
        return 1
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Find-PythonWithTk {
    $candidates = New-Object System.Collections.Generic.List[string]
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { $candidates.Add($cmd.Source) }
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher -and $pyLauncher.Source) {
        try {
            $output = & $pyLauncher.Source -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $output) {
                $candidates.Add((($output | Select-Object -First 1) + '').Trim())
            }
        } catch { }
    }
    foreach ($version in @('Python314', 'Python313', 'Python312', 'Python311', 'Python310')) {
        $candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\$version\python.exe"))
    }
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($base) {
            foreach ($version in @('Python314', 'Python313', 'Python312', 'Python311', 'Python310')) {
                $candidates.Add((Join-Path $base "$version\python.exe"))
            }
        }
    }
    Get-ChildItem 'C:\Python3*\python.exe' -ErrorAction SilentlyContinue | ForEach-Object {
        $candidates.Add($_.FullName)
    }
    $seen = @{}
    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        if ($seen.ContainsKey($candidate)) { continue }
        $seen[$candidate] = $true
        if (-not (Test-Path -LiteralPath $candidate)) { continue }
        $code = Invoke-PythonQuiet -PythonExe $candidate -PythonArgs @(
            '-c', 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 2)'
        )
        if ($code -eq 0) { return $candidate }
    }
    return $null
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$source = $null
foreach ($candidate in @($here, (Join-Path $here 'tools'))) {
    if (Test-Path -LiteralPath (Join-Path $candidate 'miles_updates_console.py')) {
        $source = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}
if (-not $source) { throw "Application introuvable (miles_updates_console.py)." }

$python = Find-PythonWithTk
if (-not $python) {
    throw "Python 3.10+ avec Tkinter est introuvable. Installez Python 3.12 depuis python.org (option « Add python.exe to PATH », Tkinter inclus), puis relancez ce programme."
}
$pyw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pyw)) {
    $pyw = $python
}

# Verification de l'interface web (pywebview) ; repli Tkinter si indisponible.
$webviewCode = Invoke-PythonQuiet -PythonExe $python -PythonArgs @('-c', 'import webview')
if ($webviewCode -ne 0) {
    $requirements = Join-Path $source 'requirements-webui.txt'
    if (Test-Path -LiteralPath $requirements) {
        Write-Host "Installation de l'interface web (pywebview) - une seule fois..."
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & $python -m pip install --user --disable-pip-version-check --quiet -r $requirements *> $null
        } catch {
            Write-Host "ATTENTION : pip a signale une erreur pendant l'installation de pywebview."
        } finally {
            $ErrorActionPreference = $previous
        }
    }
    $webviewCode = Invoke-PythonQuiet -PythonExe $python -PythonArgs @('-c', 'import webview')
    if ($webviewCode -ne 0) {
        Write-Host "ATTENTION : pywebview n'a pas pu etre installe ; l'interface Tkinter de secours sera utilisee."
    }
}

# Copie dans un emplacement stable pour que le raccourci ne casse pas si le
# dossier telecharge/deplace change de chemin.
$installRoot = Join-Path $env:LOCALAPPDATA 'MilesUpdates\app'
New-Item -ItemType Directory -Path $installRoot -Force | Out-Null
foreach ($name in @(
    'miles_updates_console.py', 'miles_iso_drop.py', 'miles_fast_upload.py',
    'miles_tracking.py', 'miles_ui.py', 'miles_web_apps.py',
    'miles_launcher.py', 'requirements-webui.txt'
)) {
    $resc = Join-Path $source $name
    if (-not (Test-Path -LiteralPath $resc)) { throw "Fichier applicatif manquant : $resc" }
    Copy-Item -LiteralPath $resc -Destination (Join-Path $installRoot $name) -Force
}
Set-Content -Path (Join-Path $installRoot 'python-path.txt') -Value $python -Encoding ascii
foreach ($dirName in @('webui', 'assets')) {
    $srcDir = Join-Path $source $dirName
    if (Test-Path -LiteralPath $srcDir) {
        $dstDir = Join-Path $installRoot $dirName
        if (Test-Path -LiteralPath $dstDir) { Remove-Item -LiteralPath $dstDir -Recurse -Force }
        Copy-Item -LiteralPath $srcDir -Destination $dstDir -Recurse -Force
    }
}
$diagnostic = Join-Path $source 'Diagnostic Miles Updates.cmd'
if (-not (Test-Path -LiteralPath $diagnostic)) {
    $diagnostic = Join-Path $source 'miles-updates-package\Diagnostic Miles Updates.cmd'
}
if (Test-Path -LiteralPath $diagnostic) {
    Copy-Item -LiteralPath $diagnostic -Destination (Join-Path $installRoot 'Diagnostic Miles Updates.cmd') -Force
}
$installerKeys = @('Installer Miles Updates.cmd', 'LISEZ-MOI.txt')
foreach ($key in $installerKeys) {
    $candidate = Join-Path $source $key
    if (-not (Test-Path -LiteralPath $candidate)) {
        $candidate = Join-Path $source ("miles-updates-package\" + $key)
    }
    if (Test-Path -LiteralPath $candidate) {
        Copy-Item -LiteralPath $candidate -Destination (Join-Path $installRoot $key) -Force
    }
}

$icon = Join-Path $installRoot 'assets\miles-logo.ico'
if (-not (Test-Path -LiteralPath $icon)) {
    foreach ($candidate in @(
        (Join-Path $source 'assets\miles-logo.ico'),
        (Join-Path $source 'miles-iso-drop.ico'),
        (Join-Path $source 'tools\assets\miles-logo.ico'),
        (Join-Path $source 'tools\miles-iso-drop.ico')
    )) {
        if (Test-Path -LiteralPath $candidate) { $icon = (Resolve-Path -LiteralPath $candidate).Path; break }
    }
}

$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop 'Miles Updates.lnk'
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
$sc.TargetPath = $pyw
$sc.Arguments = '"' + (Join-Path $installRoot 'miles_launcher.py') + '"'
$sc.WorkingDirectory = $installRoot
if (Test-Path -LiteralPath $icon) { $sc.IconLocation = $icon }
$sc.Description = 'Miles Updates - publier et approuver les mises a jour signees'
$sc.Save()
Write-Host "Application installée : $installRoot"
Write-Host "Raccourci cree : $lnk"
Write-Host "Lancez « Miles Updates » sur le Bureau, collez votre jeton GitHub fine-grained puis Enregistrer."
Write-Host "En cas de souci de lancement : ouvrir $installRoot\Diagnostic Miles Updates.cmd"
