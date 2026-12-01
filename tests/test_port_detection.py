"""--port auto picks the Arduino by USB vendor ID.

Run from the repository root: python -m pytest tests/test_port_detection.py
"""
from types import SimpleNamespace as Port

from kirc.hardware.motors import pick_arduino_port, resolve_port

def test_port_detection():
    elegoo = Port(device="/dev/ttyACM0", vid=0x2341)
    ch340 = Port(device="/dev/ttyUSB0", vid=0x1A86)
    pi_uart = Port(device="/dev/ttyAMA0", vid=None)
    camera = Port(device="/dev/ttyACM1", vid=0x1234)

    assert pick_arduino_port([pi_uart, elegoo, camera]) == "/dev/ttyACM0"
    assert pick_arduino_port([ch340, pi_uart]) == "/dev/ttyUSB0"
    for ports, words in [([pi_uart, camera], "No Arduino"), ([elegoo, ch340], "More than one")]:
        try:
            pick_arduino_port(ports)
            raise AssertionError("expected an error")
        except RuntimeError as error:
            assert words in str(error), error
    assert resolve_port("/dev/serial0") == "/dev/serial0"  # Names pass through unchanged
    print("Port detection test: PASSED")
