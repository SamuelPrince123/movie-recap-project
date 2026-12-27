@echo off
title Movie Recap Studio Launcher
cd /d "%~dp0"

echo ==========================================
echo  Movie Recap Studio - Starting...
echo ==========================================
echo.

echo [1/3] Starting backend (uvicorn)...
start "Movie Recap Backend" cmd /k "cd /d "%~dp0" && call backend\venv\Scripts\activate.bat && uvicorn backend.app.main:app --reload --port 8000"

echo [2/3] Waiting for backend to be ready...
timeout /t 5 /nobreak >nul

echo [3/3] Opening dashboard in browser...
start "" "https://samuelprince123.github.io/movie-recap-project/frontend/pages/dashboard.html"

echo.
echo ==========================================
echo  Done. The backend runs in the new window.
echo  Close that window when you are done for the day.
echo  Worker will auto-start when the dashboard loads.
echo ==========================================
echo.
timeout /t 4
