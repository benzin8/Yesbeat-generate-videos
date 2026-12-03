@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PY_BOOTSTRAP_DIR=%LOCALAPPDATA%\YesBeat\Python312"
cd /d "%~dp0"

echo ============================================================
echo   YESBEAT Video Generator - Auto Setup ^& Demo Generation
echo ============================================================
echo.

if exist ".venv\Scripts\python.exe" goto :venv_ready

call :find_python
if defined PY_EXE goto :create_venv

echo [INFO] Python 3.10+ not found. Downloading Python from GitHub or python.org...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_python.ps1"
if errorlevel 1 (
    echo [ERROR] Automatic Python installation failed. See the message above.
    pause
    exit /b 1
)
call :find_python
if defined PY_EXE goto :create_venv

echo [ERROR] Could not find or install Python 3.10+.
echo See "%LOCALAPPDATA%\YesBeat\python-install.log" for installation details.
pause
exit /b 1

:create_venv
echo [1/3] Creating virtual environment (.venv) using "%PY_EXE%"...
"%PY_EXE%" -m venv ".venv"
if errorlevel 1 (
    echo [ERROR] Failed to create .venv.
    pause
    exit /b 1
)

:venv_ready
echo [2/3] Installing / verifying dependencies (PySide6, Pillow, numpy, FFmpeg)...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install packages from requirements.txt.
    pause
    exit /b 1
)

echo.
echo [3/3] Generating 1080p promo videos for bundled YesBeat mixes...
".venv\Scripts\python.exe" main.py --cli --duration 20 --limit 2 %*
if errorlevel 1 (
    echo [ERROR] Video generation exited with an error.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   DONE! Videos saved to: "%CD%\output"
echo   Opening output folder and launching desktop UI...
echo ============================================================
if exist "output" start "" explorer "%CD%\output"
start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0

:find_python
set "PY_EXE="
if exist "%PY_BOOTSTRAP_DIR%\python.exe" (
    "%PY_BOOTSTRAP_DIR%\python.exe" -c "import sys, venv, ensurepip; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PY_EXE=%PY_BOOTSTRAP_DIR%\python.exe"
        exit /b 0
    )
)
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)"') do set "PY_EXE=%%P"
    if defined PY_EXE exit /b 0
)
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)"') do set "PY_EXE=%%P"
    if defined PY_EXE exit /b 0
)
for %%D in (Python314 Python313 Python312 Python311 Python310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\%%D\python.exe" (
        set "PY_EXE=%LOCALAPPDATA%\Programs\Python\%%D\python.exe"
        exit /b 0
    )
    if exist "C:\%%D\python.exe" (
        set "PY_EXE=C:\%%D\python.exe"
        exit /b 0
    )
    if exist "%ProgramFiles%\%%D\python.exe" (
        set "PY_EXE=%ProgramFiles%\%%D\python.exe"
        exit /b 0
    )
)
exit /b 1
