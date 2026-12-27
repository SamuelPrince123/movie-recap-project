@echo off
title Movie Recap Studio Launcher
cd /d "%~dp0"

echo ==========================================
echo  Movie Recap Studio - Starting...
echo ==========================================
echo.

echo [1/3] Starting backend (uvicorn) in a new window...
start "Movie Recap Backend" "%~dp0start-backend.bat"

echo [2/3] Waiting for backend to be ready...
timeout /t 5 /nobreak >nul

echo [3/3] Opening dashboard in Chrome...
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" "https://samuelprince123.github.io/movie-recap-project/frontend/pages/dashboard.html"

echo.
echo ==========================================
echo  Done. Backend runs in the new window.
echo  Close that window when done for the day.
echo ==========================================
echo.
timeout /t 4
