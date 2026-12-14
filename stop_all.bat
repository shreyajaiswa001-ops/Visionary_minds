@echo off
setlocal EnableExtensions
set "MODE=%~1"
title Stopping NoticeX System...
echo Stopping all NoticeX services...

rem Close only the terminal windows created by run_all.bat.
rem Do not use a broad "NoticeX*" filter here: that can also match a browser tab.
taskkill /F /T /FI "WINDOWTITLE eq NoticeX - AI Backend*" >nul 2>&1
taskkill /F /T /FI "WINDOWTITLE eq NoticeX - Demo Backend*" >nul 2>&1
taskkill /F /T /FI "WINDOWTITLE eq NoticeX - Demo Messenger UI*" >nul 2>&1
taskkill /F /T /FI "WINDOWTITLE eq NoticeX - Main UI*" >nul 2>&1

ping 127.0.0.1 -n 2 >nul

rem Stop anything still listening on the four NoticeX ports.
rem /T is important: Flask's debug reloader and npm start child processes too.
for %%P in (5000 5001 5173 5174) do (
  for /f "tokens=5" %%A in ('netstat -ano ^| findstr /C:":%%P " ^| findstr /C:"LISTENING"') do taskkill /F /T /PID %%A >nul 2>&1
)

echo All NoticeX backend and frontend processes stopped.
if /I not "%MODE%"=="--auto" pause
exit /b 0
