@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment...
    python -m venv .venv || goto :err
)

echo [2/3] Installing dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :err

echo [3/3] Building standalone BanglaTTS.exe with PyInstaller...
set "EXTRA_DATA="
if exist "models\bn_BD-google-medium.onnx" (
    if exist "models\bn_BD-google-medium.onnx.json" (
        echo Bundling offline Piper model inside EXE...
        set "EXTRA_DATA=--add-data models;models"
    )
)

".venv\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed ^
    --name BanglaTTS ^
    --collect-all piper_tts ^
    %EXTRA_DATA% ^
    app.py || goto :err

echo.
echo Build succeeded! Standalone executable:
echo   %~dp0dist\BanglaTTS.exe
pause
exit /b 0

:err
echo Build failed.
pause
exit /b 1
