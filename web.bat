@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" -m speech_to_text.web %*
) else (
    python -m speech_to_text.web %*
)
if errorlevel 1 (
    echo No se pudo abrir la interfaz. Comprueba Python y los modelos locales.
    pause
    exit /b 1
)
