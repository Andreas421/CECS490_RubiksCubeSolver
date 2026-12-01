# K.I.R.C.

Touchscreen control, IMX708 color detection, cube reconstruction, and a separate
solve command for a Raspberry Pi 4. This branch reorganizes the working `dev`
code; it does not change the calibrated color ranges or scanning movement plan.

## Start here

Run commands from the repository root. On the Pi, prepare dependencies once:

```bash
bash setup-pi.sh
```

This creates `.venv-pi` using Raspberry Pi OS's Picamera2, OpenCV, NumPy, and
PyQt5 packages. It installs Kociemba and pyserial locally. Do not copy a Windows
virtual environment onto the Pi or commit virtual environments to Git.

```bash
# Demo: simulated camera and motor movements
.venv-pi/bin/python -m kirc

# Current Pi setup: live camera preview, no motors
.venv-pi/bin/python -m kirc --camera --fullscreen

# Later: live camera plus an Arduino Mega R3 over USB serial
.venv-pi/bin/python -m kirc --camera --port auto --fullscreen
```

`python main.py` accepts the same options. Ctrl+Q closes the UI and releases the
camera/controller. The UI must be launched on the Pi desktop, not a plain SSH
session without a graphical display.

For Windows development/demo mode:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements-desktop.txt
.venv\Scripts\python -m kirc
```

The Pi camera is imported only in camera mode, so demo mode needs no Picamera2.
`python -m kirc --help` lists the launch options without opening the UI.

## Scan and solve are separate

1. Load the cube WHITE on top and GREEN in front.
2. SCAN executes the scan movement plan, takes 12 captures, records the 48
   non-center stickers, reconstructs the cube's current state, and calculates
   solution moves. The cube is left in its post-scan state.
3. The UI displays the solution and waits. **No solution moves run until SOLVE
   is pressed.** Do not move or replace the cube between SCAN and SOLVE.
4. SOLVE executes the prepared moves once. A new scan is required afterward.

With no motor connection, live camera preview works but automatic SCAN/SOLVE are
disabled. Simulated motor acknowledgments cannot stand in for real turns while
reading a physical cube. Keyboard-only capture testing is not included in this
cleanup; it remains a possible later feature.

STOP prevents the next operation; it cannot interrupt a motor command already
sent to the controller. It is not a physical emergency stop. Failures/stops
invalidate and clear the prepared solution. Check the cube before scanning again.

## Layout

```text
main.py                  optional root launcher
kirc/
  __main__.py            python -m kirc
  config.py              face/color mapping, HSV ranges, detection grid settings
  scanning.py            scan plan, capture retries, state reconstruction
  camera/                Picamera2 adapter and OpenCV color detection
  cube/                  facelet tracking and Kociemba solver
  hardware/motors.py     simulated motors and existing USB serial adapter
  ui/                    application CLI, Qt worker, window, preview, assets
tests/                   hardware-free regressions and Qt workflow tests
tools/                   optional camera checks and scan visualization
setup-pi.sh              Raspberry Pi OS setup
requirements*.txt        runtime dependencies
```

Imports use the `kirc` package; no runtime `sys.path` changes are required. The
worker owns camera access and blocking scan/solve jobs on a Qt background thread.
UI updates cross threads using signals. Preserve that boundary when adding code.

## Check the camera or scanner without the UI

Close the UI first so only one process owns the camera.

```bash
.venv-pi/bin/python -m kirc.camera.real_camera
# p: stable face-color capture; h: center HSV; q: quit

.venv-pi/bin/python -m kirc.scanning
# Entirely simulated scan/reconstruction/solve check; no hardware moves.

.venv-pi/bin/python -m tools.camera_mapping
# Interactive, real-camera mapping check; never part of automated tests.

.venv-pi/bin/python -m tools.verify_scan_sequence
.venv-pi/bin/python -m tools.scan_simulator
```

## Automated checks

```bash
.venv-pi/bin/python -m pip install --no-cache-dir pytest
QT_QPA_PLATFORM=offscreen .venv-pi/bin/python -m pytest -q
```

On Windows, use `.venv\Scripts\python -m pytest -q`. Tests select offscreen Qt if
no platform override was supplied. No test opens the real camera or serial port.
Coverage includes scan/restoration/retries, motor failure handling, serial
protocol/port selection, color detection, and the SCAN-then-SOLVE UI workflow.

## Arduino Mega R3: integration still pending hardware validation

Use USB serial rather than direct GPIO TX/RX wiring. The existing adapter uses
115200 baud, optional USB port detection, and acknowledgment deadlines:

```text
Pi:       PING                 Mega: PONG
Pi:       MOVE <id> <moves>     Mega: ACK <id>, then DONE <id>
Mega:     ERR <id> <code>       reports a failed command
Mega:     READY                 signals a controller restart
```

Move examples: `F`, `R'`, `U2`, `F+B`. Scanner tracking advances only after a
successful motor acknowledgment. Actual pin assignments, step counts,
directions, drivers, and matching Mega firmware must be verified before physical
scanning/solving. Firmware is not included in this checkout. Linux may require
serial-device permissions for the user's account. Do not use `sudo` to launch
the UI as a permissions workaround.

## Migration from dev

Keep your existing `~/kirc490` source/environment until this version has been
checked on the Pi. The old `CV/` and `Touchscreen/` source paths are replaced by
`kirc/`; use the new launch commands above. Existing virtual environments may
still be used by giving their Python executable's absolute path.

The committed Windows `.venv`, generated bytecode/caches, and unused duplicate
`CV/legacy` implementations were removed. Useful regression tests remain. Git
history has not been rewritten; old versions are available on `dev` and in
history. This reduces checked-out files but does not remove old blobs from an
existing `.git` directory. Never delete the Pi's working environment merely
because a new source layout is available.
