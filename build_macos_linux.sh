#!/usr/bin/env sh
# Optional local packaging helper. Requires PyInstaller installed in your environment.
set -eu
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt pyinstaller
python3 -m PyInstaller --noconfirm --windowed --name EyeCue app.py
printf '\nCreated application bundle under dist/EyeCue\n'
