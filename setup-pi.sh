#!/usr/bin/env bash
# Run with: bash setup-pi.sh (as your normal Pi user).
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
sudo apt update
sudo apt install -y python3-pyqt5 qtwayland5 python3-opencv python3-numpy \
  python3-picamera2 python3-venv python3-dev build-essential libffi-dev
python3 -m venv --system-site-packages .venv-pi
.venv-pi/bin/python -m pip install --no-cache-dir -r requirements.txt
printf '\nReady. Camera preview: .venv-pi/bin/python -m kirc --camera --fullscreen\n'
