@echo off
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
echo Installing dependencies...
pip install -r requirements.txt
echo Starting CampusNotes...
python app.py
pause
