"""K.I.R.C. touchscreen.

python main.py                        Demo: simulated camera and motors
python main.py --camera --fullscreen  Pi: live camera (motors not connected yet)
"""
import argparse
import sys
from pathlib import Path

from PyQt5.QtWidgets import QApplication

# Make the existing CV modules importable from any working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "CV"))

from ui.main_window import MainWindow


def main():
    parser = argparse.ArgumentParser(description="K.I.R.C. touchscreen")
    parser.add_argument("--camera", action="store_true", help="use the Pi camera")
    parser.add_argument("--fullscreen", action="store_true")
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    window = MainWindow(demo=not args.camera)
    if args.fullscreen:
        window.showFullScreen()
    else:
        window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
