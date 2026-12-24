@echo off
rem Installs the Python packages (first time only) and starts TimetablePro.
cd /d "%~dp0"
where python >nul 2>nul || (echo Python was not found. Install it from python.org and tick "Add to PATH". & pause & exit /b 1)
python -c "import flask, reportlab" 2>nul || python -m pip install flask reportlab || (pause & exit /b 1)
start "" http://127.0.0.1:5000
python app\app.py
pause
