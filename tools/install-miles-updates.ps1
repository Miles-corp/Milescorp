# Installe le raccourci bureau « Miles Updates » sur ce PC Windows.
# Fonctionne dans le depot (tools\install-miles-updates.ps1) ou dans le paquet
# autonome (fichiers cote a cote, avec « Installer Miles Updates.cmd »).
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
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = $null
$icon = $null
foreach ($candidate in @(
    (Join-Path $here 'miles_updates_console.py'),
    (Join-Path $here 'tools\miles_updates_console.py')
)) {
    if (Test-Path $candidate) { $script = (Resolve-Path $candidate).Path; break }
}
if (-not $script) { throw "Application introuvable (miles_updates_console.py)." }
foreach ($candidate in @(
    (Join-Path $here 'assets\miles-logo.ico'),
    (Join-Path $here 'miles-iso-drop.ico'),
    (Join-Path $here 'tools\assets\miles-logo.ico'),
    (Join-Path $here 'tools\miles-iso-drop.ico')
)) {
    if (Test-Path $candidate) { $icon = (Resolve-Path $candidate).Path; break }
}

$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $python) {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe')
    ) + @(Get-ChildItem 'C:\Python3*\python.exe' -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    $python = $candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}
if (-not $python) {
    throw "Python 3.12 est requis. Installez-le depuis python.org (option « Add python.exe to PATH », Tkinter inclus), puis relancez ce programme."
}
$pyw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
if (-not (Test-Path $pyw)) {
    $pyw = $python
}

$tkCode = Invoke-PythonQuiet -PythonExe $python -PythonArgs @('-c', 'import tkinter, ctypes, json, urllib.request')
if ($tkCode -ne 0) {
    throw "Cette installation de Python ne contient pas Tkinter. Reinstallez Python depuis python.org (Tkinter est inclus par defaut)."
}

$webviewCode = Invoke-PythonQuiet -PythonExe $python -PythonArgs @('-c', 'import webview')
if ($webviewCode -ne 0) {
    $requirements = Join-Path $here 'requirements-webui.txt'
    if (-not (Test-Path $requirements)) {
        $requirements = Join-Path $here 'tools\requirements-webui.txt'
    }
    if (Test-Path $requirements) {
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

$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop 'Miles Updates.lnk'
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
$sc.TargetPath = $pyw
$sc.Arguments = '"' + $script + '"'
$sc.WorkingDirectory = (Split-Path -Parent $script)
if ($icon) { $sc.IconLocation = $icon }
$sc.Description = 'Miles Updates - publier et approuver les mises a jour signees'
$sc.Save()
Write-Host "Raccourci cree : $lnk"
Write-Host "Lancez « Miles Updates » sur le Bureau, collez votre jeton GitHub fine-grained puis Enregistrer."
