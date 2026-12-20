@echo off
REM One-click setup: creates a fresh virtual environment, installs everything, re-analyses notes, starts the app.
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    py -3.12 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || py -3 -m venv .venv
) else (
    python -m venv .venv
)

call .venv\Scripts\activate.bat
python --version
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Install failed. If Python is 3.14/3.15, install Python 3.12 from python.org and run this again.
    pause
    exit /b 1
)

echo Re-analysing existing notes...
python reprocess.py

echo Starting CampusNotes on http://localhost:5000
python app.py
pause
