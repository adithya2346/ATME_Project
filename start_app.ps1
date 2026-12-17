<#
.SYNOPSIS
Launch the integrated ENERGIX AI 4.0 FastAPI backend (port 8000) and React Vite SPA (port 5173) or Streamlit UI (port 8501).
#>
param(
    [ValidateSet("React", "Streamlit")]
    [string]$Ui = "React"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

function Resolve-Python {
    $venvPython = Join-Path $RepoRoot "model\.venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        return $venvPython
    }
    $localVenv = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $localVenv) {
        return $localVenv
    }
    $py311 = Get-Command py -ErrorAction SilentlyContinue
    if ($py311) {
        return "py"
    }
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCmd) {
        return $pythonCmd.Source
    }
    throw "Python 3.11 interpreter not found. Create a venv and run 'pip install -r requirements.txt'."
}

function Test-PortInUse {
    param([int]$Port)
    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start()
        return $false
    } catch {
        return $true
    } finally {
        if ($listener) {
            $listener.Stop()
        }
    }
}

$PythonExe = Resolve-Python
$PyPrefix = @()
if ($PythonExe -eq "py") {
    $PyPrefix = @("-3.11")
}

Write-Host "Checking Python 3.11 and required ENERGIX 4.0 packages..."
& $PythonExe @PyPrefix -c "import sys, numpy, pandas, scipy, lightgbm, xgboost, fastapi, uvicorn, pydantic, sqlalchemy, alembic; assert sys.version_info[:2] == (3, 11), f'Python 3.11 required, got {sys.version}'"
if ($LASTEXITCODE -ne 0) {
    throw "Dependency check failed. Run: pip install -r requirements.txt"
}

$uiPort = if ($Ui -eq "React") { 5173 } else { 8501 }
foreach ($port in @(8000, $uiPort)) {
    if (Test-PortInUse -Port $port) {
        throw "Port $port is already in use. Free port $port before starting ENERGIX AI (existing processes were not terminated)."
    }
}

$apiProc = $null
$dashProc = $null
try {
    Write-Host "Verifying PostgreSQL schema migrations (alembic upgrade head)..."
    $envMode = if ($env:ENERGIX_ENV) { $env:ENERGIX_ENV.Trim().ToLowerInvariant() } else { "development" }
    if (-not $env:ENERGIX_JWT_SECRET -and ($envMode -notin @("production", "prod", "staging")) -and -not $env:ENERGIX_ALLOW_EPHEMERAL_JWT) {
        $env:ENERGIX_ALLOW_EPHEMERAL_JWT = "true"
        Write-Host "Notice: ENERGIX_JWT_SECRET is unset; enabling ENERGIX_ALLOW_EPHEMERAL_JWT=true for this local dev session."
    }
    & $PythonExe @PyPrefix -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL unavailable or migration failed. Start Docker service ('docker compose up -d') or check ENERGIX_DATABASE_URL."
    }

    Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..."
    $apiArgs = $PyPrefix + @("-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000")
    $apiProc = Start-Process -FilePath $PythonExe -ArgumentList $apiArgs -WorkingDirectory $RepoRoot -PassThru -NoNewWindow

    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        if ($apiProc.HasExited) {
            throw "FastAPI backend exited unexpectedly with code $($apiProc.ExitCode)."
        }
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8000/" -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) {
                $ready = $true
                break
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $ready) {
        throw "FastAPI backend did not respond on http://127.0.0.1:8000 within 20 seconds."
    }
    Write-Host "Backend ready: http://127.0.0.1:8000/docs"

    if ($Ui -eq "React") {
        $npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
        if (-not $npmCmd) {
            throw "npm.cmd not found in PATH for React UI launch. Use '-Ui Streamlit' or install Node.js."
        }
        Write-Host "Starting React Vite UI on http://127.0.0.1:5173 ..."
        $dashProc = Start-Process -FilePath $npmCmd.Source -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "5173") -WorkingDirectory (Join-Path $RepoRoot "frontend") -PassThru -NoNewWindow
        Write-Host ""
        Write-Host "ENERGIX AI 4.0 is running:"
        Write-Host "  React UI  : http://127.0.0.1:5173"
        Write-Host "  API Docs  : http://127.0.0.1:8000/docs"
    } else {
        Write-Host "Starting legacy Streamlit dashboard on http://127.0.0.1:8501 ..."
        $dashArgs = $PyPrefix + @("-m", "streamlit", "run", "dashboard/app.py", "--server.port", "8501", "--server.headless", "true")
        $dashProc = Start-Process -FilePath $PythonExe -ArgumentList $dashArgs -WorkingDirectory $RepoRoot -PassThru -NoNewWindow
        Write-Host ""
        Write-Host "ENERGIX AI is running:"
        Write-Host "  Dashboard : http://127.0.0.1:8501"
        Write-Host "  API Docs  : http://127.0.0.1:8000/docs"
    }
    Write-Host "Press Ctrl+C to shut down both servers cleanly."

    while ($true) {
        if ($apiProc.HasExited) {
            throw "FastAPI backend stopped unexpectedly with code $($apiProc.ExitCode)."
        }
        if ($dashProc.HasExited) {
            throw "Frontend process stopped unexpectedly with code $($dashProc.ExitCode)."
        }
        Start-Sleep -Seconds 1
    }
} finally {
    foreach ($proc in @($dashProc, $apiProc)) {
        if ($proc -and -not $proc.HasExited) {
            Write-Host "Stopping process PID $($proc.Id) ..."
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
