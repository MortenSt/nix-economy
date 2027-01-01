@echo off
setlocal
rem N.I.X. Economy launcher: sets itself up on first start, then opens the window.
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" goto packages
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during installation. Then run this file again.
  pause
  exit /b 1
)
echo First start: setting up N.I.X. Economy. This takes a minute ...
%PY% -m venv .venv
if errorlevel 1 (
  echo Could not create the Python environment.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo Could not install the required packages. Check your internet connection and try again.
  rmdir /s /q .venv
  pause
  exit /b 1
)

:packages
rem Packages added in later versions (Pillow, for the screen reader's own digit reader)
".venv\Scripts\python.exe" -c "import PIL" >nul 2>nul || ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt

:stubs
if exist "gen\sc\game\telemetry\v1\api_pb2.py" goto run
if not exist gen mkdir gen
".venv\Scripts\python.exe" -m grpc_tools.protoc -Iproto --python_out=gen --grpc_python_out=gen proto\sc\game\telemetry\v1\api.proto proto\sc\game\telemetry\v1\types.proto
if errorlevel 1 (
  echo Could not prepare the telemetry interface files.
  pause
  exit /b 1
)

:run
start "" ".venv\Scripts\pythonw.exe" nix_economy.pyw
