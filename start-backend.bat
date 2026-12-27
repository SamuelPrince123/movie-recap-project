@echo off
cd /d "%~dp0"
call backend\venv\Scripts\activate.bat
uvicorn backend.app.main:app --reload --port 8000
pause
