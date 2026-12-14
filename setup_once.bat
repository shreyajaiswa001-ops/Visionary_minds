@echo off
setlocal EnableExtensions
title NoticeX - One-Time Setup
set "ROOT=%~dp0"
set "VENV_DIR=%ROOT%.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "MODE=%~1"

echo ========================================================
echo         NoticeX - One-Time Setup
echo ========================================================
echo.

rem Find Python: prefer the Windows py launcher, then python on PATH.
set "PYTHON="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PYTHON=py -3"
if not defined PYTHON (
  python --version >nul 2>&1
  if not errorlevel 1 set "PYTHON=python"
)
if not defined PYTHON goto :no_python

where node >nul 2>&1
if errorlevel 1 goto :no_node
where npm >nul 2>&1
if errorlevel 1 goto :no_node

echo Python:
%PYTHON% --version
echo Node:
node --version
echo npm:
call npm --version
echo.

if /I "%MODE%"=="--check" (
  echo Check complete. Run setup_once.bat without --check to install dependencies.
  exit /b 0
)

if not exist "%VENV_PY%" (
  echo Creating Python virtual environment...
  %PYTHON% -m venv "%VENV_DIR%"
  if errorlevel 1 goto :fail
) else (
  echo Python virtual environment already exists.
)

echo.
echo Installing backend dependencies...
"%VENV_PY%" -m pip install --upgrade pip --disable-pip-version-check
if errorlevel 1 goto :fail

"%VENV_PY%" -m pip install -r "%ROOT%NoticeX_Backend_AI_Integrated (1)\NoticeX_share_folder\requirements.txt" --disable-pip-version-check
if errorlevel 1 goto :fail

"%VENV_PY%" -m pip install -r "%ROOT%noticex_demo_messenger\backend\requirements.txt" --disable-pip-version-check
if errorlevel 1 goto :fail

echo.
echo Installing frontend dependencies...
call :npm_install "%ROOT%shrushti_work"
if errorlevel 1 goto :fail

call :npm_install "%ROOT%noticex_demo_messenger\frontend"
if errorlevel 1 goto :fail

echo.
echo ========================================================
echo Setup complete.
echo Double-click run_all.bat to start NoticeX.
echo ========================================================
if /I not "%MODE%"=="--auto" pause
exit /b 0


:npm_install
pushd "%~1"
if not exist "package.json" (
  echo [ERROR] package.json not found in %~1
  popd
  exit /b 1
)
call npm install --no-audit --no-fund
set "NPM_RESULT=%ERRORLEVEL%"
popd
if not "%NPM_RESULT%"=="0" exit /b %NPM_RESULT%
exit /b 0


:no_python
echo.
echo [ERROR] Python was not found.
echo Install Python 3.12 or newer from https://www.python.org/downloads/
echo During installation, tick "Add Python to PATH".
if /I not "%MODE%"=="--auto" pause
exit /b 1


:no_node
echo.
echo [ERROR] Node.js or npm was not found.
echo Install Node.js 22 LTS or newer from https://nodejs.org/
if /I not "%MODE%"=="--auto" pause
exit /b 1


:fail
echo.
echo [ERROR] Setup failed. Read the message above.
if /I not "%MODE%"=="--auto" pause
exit /b 1
