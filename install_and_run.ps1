$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

$logDir = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$logPath = Join-Path $logDir 'setup_and_run.log'

try {
    Start-Transcript -Path $logPath -Append | Out-Null
} catch {
    # Continue even if transcript cannot be started.
}

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Test-PythonCommand([string]$Command, [string[]]$PrefixArgs) {
    try {
        $output = & $Command @PrefixArgs -c "import sys; print(sys.version_info.major, sys.version_info.minor)" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $output) { return $false }
        $parts = ($output | Select-Object -Last 1).Trim().Split(' ')
        if ($parts.Count -lt 2) { return $false }
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        return ($major -eq 3 -and $minor -ge 11 -and $minor -le 13)
    } catch {
        return $false
    }
}

function Find-Python {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($versionArg in @('-3.12', '-3.13', '-3.11')) {
            if (Test-PythonCommand 'py.exe' @($versionArg)) {
                return @{ Command = 'py.exe'; Args = @($versionArg) }
            }
        }
    }

    if (Get-Command python.exe -ErrorAction SilentlyContinue) {
        if (Test-PythonCommand 'python.exe' @()) {
            return @{ Command = 'python.exe'; Args = @() }
        }
    }

    $known = @(
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:ProgramFiles\Python313\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$env:ProgramFiles\Python311\python.exe"
    )
    foreach ($candidate in $known) {
        if (Test-Path -LiteralPath $candidate) {
            if (Test-PythonCommand $candidate @()) {
                return @{ Command = $candidate; Args = @() }
            }
        }
    }
    return $null
}

try {
    Write-Host 'Instagram Store Collector' -ForegroundColor Green
    Write-Host 'This window will stay open so installation or startup errors remain visible.'

    $python = Find-Python
    if (-not $python) {
        Write-Step 'Python 3.11+ was not found'
        $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
        if ($winget) {
            Write-Host 'Installing Python 3.12 for the current Windows user...'
            & winget.exe install --exact --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
            if ($LASTEXITCODE -ne 0) {
                throw 'Windows Package Manager could not install Python.'
            }
            $python = Find-Python
        }
    }

    if (-not $python) {
        throw 'Python 3.11 or newer is required. Install Python from python.org, enable Add Python to PATH, and run START_HERE.bat again.'
    }

    Write-Step 'Python found'
    [string[]]$pythonArgs = $python.Args
    & $python.Command @pythonArgs --version
    if ($LASTEXITCODE -ne 0) { throw 'Python could not be started.' }

    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) {
        Write-Step 'Creating the private application environment'
        & $python.Command @pythonArgs -m venv '.venv'
        if ($LASTEXITCODE -ne 0) { throw 'The Python environment could not be created.' }
    }

    Write-Step 'Installing required packages'
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip could not be updated.' }
    & $venvPython -m pip install -r 'requirements.txt'
    if ($LASTEXITCODE -ne 0) { throw 'The required Python packages could not be installed.' }

    Write-Step 'Installing the browser used by the application'
    & $venvPython -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { throw 'Playwright Chromium could not be installed.' }

    Write-Step 'Running startup checks'
    & $venvPython -c "import tkinter, openpyxl, playwright; print('Startup checks passed.')"
    if ($LASTEXITCODE -ne 0) { throw 'A startup dependency check failed.' }

    if (-not (Test-Path -LiteralPath 'data/synthetic-workbook.xlsx')) {
        Write-Step 'Creating a synthetic example workbook'
        & $venvPython -m instagram_store_collector.create_example_workbook
        if ($LASTEXITCODE -ne 0) { throw 'The example workbook could not be generated.' }
    }

    Write-Step 'Opening the application'
    & $venvPython 'app.py'
    if ($LASTEXITCODE -ne 0) { throw "The application closed with error code $LASTEXITCODE." }
}
catch {
    Write-Host ""
    Write-Host 'ERROR' -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Diagnostic log: $logPath"
    try { Stop-Transcript | Out-Null } catch {}
    Read-Host 'Press Enter to close'
    exit 1
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
