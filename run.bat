@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "VENV_PY=venv\Scripts\python.exe"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "EXIT_CODE=1"
set "DOUBLE_CLICK="
echo %cmdcmdline% | "%SystemRoot%\System32\find.exe" /i "%~nx0" >nul && set "DOUBLE_CLICK=1"

if not exist "%VENV_PY%" (
    call :find_python || goto :finish
    call :create_venv || goto :finish
)
"%VENV_PY%" -c "import rich" >nul 2>&1 || (
    "%VENV_PY%" -m pip install -r requirements-local.txt || goto :finish
)
"%VENV_PY%" -m speech_to_text %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="3" goto :finish

"%VENV_PY%" -m pip install -r requirements.txt || goto :finish
"%VENV_PY%" -m speech_to_text %*
set "EXIT_CODE=%ERRORLEVEL%"
goto :finish

:find_python
for %%P in ("python" "py -3") do (
    %%~P -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && (
        set "PY_CMD=%%~P"
        exit /b 0
    )
)
echo ERROR: se necesita Python 3.10 o superior en el PATH.
exit /b 1

:create_venv
echo Creando el entorno virtual...
%PY_CMD% -m venv venv
exit /b %ERRORLEVEL%

:finish
if defined DOUBLE_CLICK if not defined SPEECH_TO_TEXT_NO_PAUSE pause
exit /b %EXIT_CODE%
