@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "REPO_OWNER=benzin8"
set "REPO_NAME=Yesbeat-generate-videos"
set "REPO_GIT=https://github.com/benzin8/Yesbeat-generate-videos.git"
set "REPO_ZIP=https://github.com/benzin8/Yesbeat-generate-videos/archive/refs/heads/main.zip"

echo ============================================================
echo   YESBEAT Video Generator - GitHub Downloader ^& Installer
echo ============================================================
echo.

REM If launched directly from inside an already downloaded repo folder:
if exist "%~dp0main.py" (
    if exist "%~dp0.git" (
        where git >nul 2>&1 && git -C "%~dp0" pull --ff-only
    )
    call "%~dp0install_and_generate.bat" %*
    exit /b %ERRORLEVEL%
)

set "TARGET_DIR=%~dp0%REPO_NAME%"

REM Try git clone / pull first if git is installed
where git >nul 2>&1
if not errorlevel 1 (
    if exist "%TARGET_DIR%\.git" (
        echo [GitHub] Updating existing repository in "%TARGET_DIR%"...
        git -C "%TARGET_DIR%" pull --ff-only
        goto :run_installer
    )
    if not exist "%TARGET_DIR%\main.py" (
        echo [GitHub] Cloning %REPO_GIT% ...
        git clone "%REPO_GIT%" "%TARGET_DIR%"
        if not errorlevel 1 goto :run_installer
    )
)

REM Fallback: download ZIP directly from GitHub without needing Git installed!
echo [GitHub] Downloading archive %REPO_ZIP% ...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'; " ^
  "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; " ^
  "$zip = Join-Path $env:TEMP ('yb_gh_' + [guid]::NewGuid().ToString('N') + '.zip'); " ^
  "$ext = Join-Path $env:TEMP ('yb_gh_ext_' + [guid]::NewGuid().ToString('N')); " ^
  "if (Get-Command curl.exe -ErrorAction SilentlyContinue) { & curl.exe -fSL '%REPO_ZIP%' -o $zip } else { Invoke-WebRequest -Uri '%REPO_ZIP%' -OutFile $zip -UseBasicParsing }; " ^
  "Expand-Archive -LiteralPath $zip -DestinationPath $ext -Force; " ^
  "$inner = Get-ChildItem -LiteralPath $ext -Directory | Select-Object -First 1; " ^
  "if (-not (Test-Path -LiteralPath '%TARGET_DIR%')) { New-Item -ItemType Directory -Force -Path '%TARGET_DIR%' | Out-Null }; " ^
  "Copy-Item -Path (Join-Path $inner.FullName '*') -Destination '%TARGET_DIR%' -Recurse -Force; " ^
  "Remove-Item -LiteralPath $zip, $ext -Recurse -Force"
if errorlevel 1 (
    echo [ERROR] Failed to download repository from GitHub. Check internet connection.
    pause
    exit /b 1
)

:run_installer
if not exist "%TARGET_DIR%\install_and_generate.bat" (
    echo [ERROR] install_and_generate.bat not found in "%TARGET_DIR%".
    pause
    exit /b 1
)

call "%TARGET_DIR%\install_and_generate.bat" %*
exit /b %ERRORLEVEL%
