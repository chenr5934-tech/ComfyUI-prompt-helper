@ECHO OFF
chcp 65001 > nul
TITLE ComfyUI-prompt-helper

cd /d "%~dp0"

echo ============================================================
echo   ComfyUI-prompt-helper  [v2: AI + Anima]
echo ============================================================
echo.

REM Detect Python
SET PYTHON_CMD=
FOR /F "tokens=*" %%P IN ('where python 2^>nul') DO (
    SET PYTHON_CMD=%%P
    GOTO :found
)
FOR /F "tokens=*" %%P IN ('where python3 2^>nul') DO (
    SET PYTHON_CMD=%%P
    GOTO :found
)
FOR /F "tokens=*" %%P IN ('where py 2^>nul') DO (
    SET PYTHON_CMD=%%P
    GOTO :found
)
echo [ERROR] Python not found. Please install Python 3.10+ from https://python.org
pause
exit /b 1

:found
echo Python: %PYTHON_CMD%
echo.

REM Install dependencies (first run)
if not exist ".deps_installed" (
    echo Installing dependencies...
    "%PYTHON_CMD%" -m pip install -r requirements.txt
    if %ERRORLEVEL% NEQ 0 (
        echo [WARNING] Some dependencies failed to install
    ) else (
        echo. > .deps_installed
    )
    echo.
)

REM Kill old instance
FOR /F "tokens=5" %%P IN ('netstat -ano ^| findstr ":17860.*LISTENING"') DO taskkill /F /PID %%P 2>nul

REM Start
echo Starting... http://localhost:17860
echo ============================================================
echo.

"%PYTHON_CMD%" app.py
pause
