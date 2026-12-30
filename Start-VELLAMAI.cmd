@echo off
setlocal
cd /d "%~dp0"
title VELLAMAI Hackathon - Frontend and Backend
echo Starting VELLAMAI Hackathon...
echo Keep this window open while using the project.
echo.
if not exist "backend\.venv\Scripts\python.exe" (
    echo Python virtual environment is missing. Run scripts/dev.py install first.
    pause
    exit /b 1
)
set PYTHONUNBUFFERED=1
"backend\.venv\Scripts\python.exe" scripts\dev.py hackathon
echo.
echo VELLAMAI stopped. Review any error messages above.
pause
