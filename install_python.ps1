# Bootstrap a private Python runtime without winget, PATH changes or admin rights.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$installer = $null

function Receive-PythonInstaller {
    param([string]$Destination)
    $sources = @(
        'https://github.com/benzin8/Yesbeat-generate-videos/releases/download/python-3.12.10/python-3.12.10-amd64.exe',
        'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
    )
    foreach ($source in $sources) {
        Write-Host "[Python] Downloading: $source"
        # curl uses the machine's native network stack; Windows PowerShell may
        # fail on the same connection because of proxy or TLS differences.
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            & curl.exe -fL --connect-timeout 15 --max-time 180 --retry 1 --retry-delay 2 -o $Destination $source
            if ($LASTEXITCODE -eq 0) { return }
            Write-Host '[Python] curl failed; trying Windows PowerShell...'
        }
        try {
            Invoke-WebRequest -Uri $source -OutFile $Destination -UseBasicParsing -TimeoutSec 180
            return
        } catch {
            Write-Host "[Python] Download failed: $($_.Exception.Message)"
        }
    }
    throw 'Cannot download Python from GitHub or python.org. Check your connection, proxy or VPN, then run setup again.'
}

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
    Receive-PythonInstaller -Destination $installer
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
