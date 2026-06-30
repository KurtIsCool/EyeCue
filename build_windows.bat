@echo off
REM Optional local packaging helper. Requires Python available on PATH.
cd /d "%~dp0"
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --noconfirm --windowed --name EyeCue app.py
echo.
echo Created application bundle under dist\EyeCue
