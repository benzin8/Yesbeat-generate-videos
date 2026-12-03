# Bootstrap a private Python runtime without winget, PATH changes or admin rights.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$installer = $null

try {
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw 'YESBEAT requires 64-bit Windows for PySide6.'
    }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $runtimeRoot = Join-Path $env:LOCALAPPDATA 'YesBeat'
    $target = Join-Path $runtimeRoot 'Python312'
    $log = Join-Path $runtimeRoot 'python-install.log'
    New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null
    $installer = Join-Path ([IO.Path]::GetTempPath()) ('yesbeat-python-' + [guid]::NewGuid().ToString('N') + '.exe')
    $url = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
    Write-Host '[Python] Downloading official Python 3.12.10 installer...'
    Invoke-WebRequest -Uri $url -OutFile $installer -UseBasicParsing
    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Python Software Foundation(?:,|$)') {
        throw 'Python installer signature verification failed.'
    }
    Write-Host "[Python] Installing to $target ..."
    $installArgs = @(
        '/quiet', 'InstallAllUsers=0', ('TargetDir="' + $target + '"'),
        'Include_pip=1', 'Include_launcher=0', 'Include_test=0',
        'Include_doc=0', 'Shortcuts=0', 'PrependPath=0',
        '/log', ('"' + $log + '"')
    )
    $process = Start-Process -FilePath $installer -ArgumentList $installArgs -Wait -PassThru -WindowStyle Hidden
    if ($process.ExitCode -notin @(0, 3010)) {
        throw "Python installer returned $($process.ExitCode). Log: $log"
    }
    $python = Join-Path $target 'python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        throw "Python executable not found after installation. Log: $log"
    }
    & $python -c 'import sys, venv, ensurepip; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'
    if ($LASTEXITCODE -ne 0) {
        throw "Installed Python did not pass verification. Log: $log"
    }
    Write-Host '[Python] Ready. Continuing YESBEAT setup...'
} catch {
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($installer -and (Test-Path -LiteralPath $installer)) {
        Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue
    }
}
