@echo off
title SMART ATTENDANCE - Teacher Ke Liye
color 0A
echo ==========================================
echo   SMART ATTENDANCE - Starting...
echo   Bas 10 second ruko, sab apne aap khulega
echo ==========================================
echo.

REM Attendance wale folder me jao
cd /d %~dp0

echo [1/3] Project chalu ho raha hai...
start "ATTENDANCE SERVER" cmd /k "venv\Scripts\activate && python app.py"

timeout /t 5 /nobreak >nul

echo [2/3] Internet Link (ngrok) chalu ho raha hai...
start "NGROK LINK" cmd /k "cd /d %USERPROFILE%\Downloads\ngrok-v3-stable-windows-amd64 && ngrok http 5000 --url https://glazing-wolverine-crunching.ngrok-free.dev"

timeout /t 5 /nobreak >nul

echo [3/3] Browser khul raha hai...
start https://glazing-wolverine-crunching.ngrok-free.dev

echo.
echo ==========================================
echo   HO GAYA! Browser me project khul gaya hoga
echo   Teacher Login Password: teacher123
echo   Is window ko band mat karna
echo ==========================================
pause
