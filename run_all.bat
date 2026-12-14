@echo off
setlocal EnableExtensions
title Starting NoticeX...
set "ROOT=%~dp0"
set "VENV_PY=%ROOT%.venv\Scripts\python.exe"
set "MODE=%~1"

echo ========================================================
echo         Launching NoticeX Integrated System
echo ========================================================
echo.

if /I "%MODE%"=="--check" (
  if not exist "%VENV_PY%" (
    echo [ERROR] Python environment is missing.
    echo Run setup_once.bat first.
    exit /b 1
  )
  if not exist "%ROOT%shrushti_work\node_modules" (
    echo [ERROR] Main frontend dependencies are missing.
    echo Run setup_once.bat first.
    exit /b 1
  )
  if not exist "%ROOT%noticex_demo_messenger\frontend\node_modules" (
    echo [ERROR] Demo frontend dependencies are missing.
    echo Run setup_once.bat first.
    exit /b 1
  )
  echo Check complete. NoticeX is ready to start.
  exit /b 0
)

if not exist "%VENV_PY%" goto :bootstrap
if not exist "%ROOT%shrushti_work\node_modules" goto :bootstrap
if not exist "%ROOT%noticex_demo_messenger\frontend\node_modules" goto :bootstrap
goto :ports

:bootstrap
echo First run or missing dependencies detected.
echo Running one-time setup...
call "%ROOT%setup_once.bat" --auto
if errorlevel 1 (
  echo.
  echo [ERROR] Setup failed. Double-click setup_once.bat to see the full error.
  pause
  exit /b 1
)
echo.
echo Setup finished. Checking service ports...
goto :ports

:ports
echo Checking ports 5000, 5001, 5173 and 5174...
set "HAS_BUSY="
for %%P in (5000 5001 5173 5174) do (
  call :port_in_use %%P
  if not errorlevel 1 (
    echo   [BUSY] Port %%P is already in use.
    set "HAS_BUSY=1"
  )
)
if defined HAS_BUSY goto :ports_busy
echo All ports are free.
echo.
goto :start_services

:ports_busy
echo.
echo NoticeX may already be running, or another program is using these ports.
echo If you choose Yes, the services on these ports will be stopped first.
echo.
choice /C YN /N /M "Stop them and restart NoticeX? [Y/N] "
if errorlevel 2 goto :leave_running

echo.
echo Stopping existing services...
call "%ROOT%stop_all.bat" --auto
ping 127.0.0.1 -n 3 >nul

set "STILL_BUSY="
for %%P in (5000 5001 5173 5174) do (
  call :port_in_use %%P
  if not errorlevel 1 (
    echo [ERROR] Port %%P is still in use.
    set "STILL_BUSY=1"
  )
)
if defined STILL_BUSY (
  echo.
  echo Close the program using that port, then run run_all.bat again.
  pause
  exit /b 1
)
echo Ports are clear. Starting fresh...
echo.
goto :start_services

:leave_running
echo.
echo Existing services were left running.
echo If NoticeX is already open, visit http://localhost:5174
echo To force a fresh start, close the service windows and run this file again.
pause
exit /b 0

:start_services
echo [1/4] Starting AI Core Backend (Port 5000)...
start "NoticeX - AI Backend (:5000)" /D "%ROOT%NoticeX_Backend_AI_Integrated (1)\NoticeX_share_folder" cmd /k ""%VENV_PY%" app.py"

ping 127.0.0.1 -n 4 >nul

echo [2/4] Starting Demo Messenger Backend (Port 5001)...
start "NoticeX - Demo Backend (:5001)" /D "%ROOT%noticex_demo_messenger\backend" cmd /k ""%VENV_PY%" app.py"

ping 127.0.0.1 -n 3 >nul

echo [3/4] Starting Demo Messenger UI (Port 5173)...
start "NoticeX - Demo Messenger UI (:5173)" /D "%ROOT%noticex_demo_messenger\frontend" cmd /k "npm run dev"

ping 127.0.0.1 -n 3 >nul

echo [4/4] Starting Main Dashboard (Port 5174)...
start "NoticeX - Main UI (:5174)" /D "%ROOT%shrushti_work" cmd /k "npm run dev"

echo ========================================================
echo NoticeX is running!
echo.
echo - Demo Messenger (Source):   http://localhost:5173
echo - NoticeX Main Dashboard:    http://localhost:5174
echo.
echo Run stop_all.bat when you want to shut down.
echo ========================================================
pause
exit /b 0


:port_in_use
rem Use netstat without -p tcp so IPv6 listeners such as [::1]:5174 are detected too.
netstat -ano | findstr /C:":%~1 " | findstr /C:"LISTENING" >nul 2>&1
exit /b %errorlevel%
