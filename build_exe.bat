@echo off
setlocal
rem Builds the standalone Windows version of N.I.X. Economy (no Python needed for players):
rem   dist\NIX-Economy\NIX-Economy.exe   and   dist\NIX-Economy-<version>-windows.zip
rem Only the person making a release needs this.
rem Usage:  build_exe.bat                      (uses "py -3")
rem         build_exe.bat C:\path\python.exe   (a specific Python, 3.10 or newer, from python.org or uv)
rem Anaconda Python can not be used: its .exe builds fail with "DLL load failed while importing _ctypes".
cd /d "%~dp0"
set "VERSION=1.4.0"
set "BPY=.venv-build\Scripts\python.exe"

if exist "%BPY%" goto check
echo Creating a separate build environment ...
if "%~1"=="" (
  py -3 -m venv .venv-build
) else (
  "%~1" -m venv .venv-build
)
if not exist "%BPY%" (
  echo Could not create the build environment.
  exit /b 1
)

:check
"%BPY%" -c "import os, sys; sys.exit(1 if os.path.exists(os.path.join(sys.base_prefix, \"conda-meta\")) else 0)"
if errorlevel 1 (
  echo The build environment uses Anaconda Python, which makes broken .exe files.
  echo Delete the .venv-build folder and run:  build_exe.bat C:\path\to\python.exe
  echo with a Python from python.org or uv.
  exit /b 1
)

rem Every time, so packages added to requirements.txt later also reach an existing build environment
"%BPY%" -m pip install --quiet --disable-pip-version-check -r requirements.txt pyinstaller markdown
if errorlevel 1 exit /b 1

if not exist gen mkdir gen
"%BPY%" -m grpc_tools.protoc -Iproto --python_out=gen --grpc_python_out=gen proto\sc\game\telemetry\v1\api.proto proto\sc\game\telemetry\v1\types.proto
if errorlevel 1 exit /b 1

"%BPY%" -m PyInstaller --noconfirm --clean --windowed --name NIX-Economy --paths gen --add-data "lang;lang" --add-data "vendor;vendor" nix_economy.pyw
if errorlevel 1 (
  echo Build failed.
  exit /b 1
)
copy /y README.md dist\NIX-Economy\ >nul
"%BPY%" -m pip install --quiet --disable-pip-version-check markdown
"%BPY%" tools\readme_html.py
copy /y README.html dist\NIX-Economy\ >nul
copy /y LICENSE dist\NIX-Economy\LICENSE.txt >nul
copy /y NOTICE.md dist\NIX-Economy\ >nul
if exist "dist\NIX-Economy-%VERSION%-windows.zip" del "dist\NIX-Economy-%VERSION%-windows.zip"
powershell -NoProfile -Command "Compress-Archive -Path dist\NIX-Economy -DestinationPath dist\NIX-Economy-%VERSION%-windows.zip"
echo.
echo Done: dist\NIX-Economy-%VERSION%-windows.zip
