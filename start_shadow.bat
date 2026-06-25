@echo off
cd /d %~dp0
echo ======================================
echo   Auction Shadow Mode Launcher
echo ======================================
echo.
echo   Project: %~dp0
echo   Python: %~dp0.venv\Scripts\python.exe
echo.

if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" auction_launcher.py
) else (
    python auction_launcher.py
)

echo.
echo Exited. Press any key to close...
pause > nul
