@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Could not open the PulseCheck project directory.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Python environment not found. Run this command from the project folder:
    echo py -3.12 setup_project.py
    popd
    pause
    exit /b 1
)

rem Keep this launcher in local SQLite mode without changing your system settings.
set "DATABASE_URL="
set "REDIS_URL="
echo Starting PulseCheck in local mode.
echo Open http://127.0.0.1:8080 in your browser.
echo Keep this window open. Press Ctrl+C to stop the server.
echo.
".venv\Scripts\python.exe" -m pulsecheck
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo PulseCheck stopped with error code %EXIT_CODE%.
    pause
)
popd
exit /b %EXIT_CODE%
