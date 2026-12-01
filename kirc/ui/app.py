"""K.I.R.C. touchscreen.

python -m kirc                        Demo: simulated camera and motors
python -m kirc --camera --fullscreen  Pi: live camera, motors not connected
python -m kirc --camera --port auto --fullscreen
                                      Pi: live camera and Arduino motors (USB)
"""
import argparse
import sys


def main():
    parser = argparse.ArgumentParser(description="K.I.R.C. touchscreen")
    parser.add_argument("--camera", action="store_true", help="use the Pi camera")
    parser.add_argument("--port", help="Arduino serial port: 'auto' to find it on USB, "
                        "or a name such as /dev/ttyACM0 (USB) or /dev/serial0 (GPIO UART). "
                        "Used with --camera.")
    parser.add_argument("--fullscreen", action="store_true")
    args = parser.parse_args()

    if args.port and not args.camera:
        parser.error("--port requires --camera")

    from PyQt5.QtWidgets import QApplication
    from kirc.ui.window import MainWindow

    app = QApplication(sys.argv[:1])
    window = MainWindow(demo=not args.camera, motor_port=args.port)
    if args.fullscreen:
        window.showFullScreen()
    else:
        window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
