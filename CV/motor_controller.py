"""Motor controllers used by ScanEngine and the touchscreen.

Both classes have the same interface: move(command) blocks until the move is
finished and returns True, or raises an exception.

Pi <-> Arduino protocol (see Arduino/kirc_motor_controller/kirc_motor_controller.ino):

    Pi sends                Arduino replies
    MOVE <id> <moves>       ACK <id>     (command accepted, motors starting)
                            DONE <id>    (move finished, ready for the next one)
                            ERR <id> <code> instead of ACK/DONE on failure
    PING                    PONG
    (Arduino boot)          READY

Bring-up console (run on the Pi with the Arduino connected):
    python motor_controller.py --port auto        (or --port /dev/ttyACM0)
"""
import re
import time

# One face turn, or several faces joined with "+", e.g. "R", "U2", "F+B", "R+L'"
MOVE_PATTERN = re.compile(r"[URFDLB](?:2|')?(?:\+[URFDLB](?:2|')?)*")

DEFAULT_BAUD = 115200

# USB vendor IDs of the chips that put an Arduino Mega (or a clone such as the
# Elegoo Mega) on USB: Arduino 16U2, Arduino.org, CH340, CP210x, FTDI.
ARDUINO_USB_VIDS = {0x2341, 0x2A03, 0x1A86, 0x10C4, 0x0403}


def pick_arduino_port(ports):
    """Choose the Arduino from a list of pyserial ListPortInfo-like objects.

    The USB name can change between boots (/dev/ttyACM0 vs ttyACM1, or ttyUSB0
    on a CH340 clone), so --port auto finds it by USB vendor ID instead.
    """
    matches = [p for p in ports if getattr(p, "vid", None) in ARDUINO_USB_VIDS]
    if len(matches) == 1:
        return matches[0].device
    if not matches:
        found = ", ".join(p.device for p in ports) or "none"
        raise RuntimeError(f"No Arduino found on USB (serial ports: {found}). "
                           "Check the cable or pass the port name with --port.")
    names = ", ".join(p.device for p in matches)
    raise RuntimeError(f"More than one Arduino-like USB device ({names}). "
                       "Pass the right one with --port.")


def resolve_port(port):
    """Return port unchanged, or the detected Arduino port when port is "auto"."""
    if port != "auto":
        return port
    from serial.tools import list_ports  # pip install pyserial
    return pick_arduino_port(list_ports.comports())


def validate_command(command):
    """Reject anything the Arduino would not understand before sending it."""
    if not isinstance(command, str) or not MOVE_PATTERN.fullmatch(command):
        raise ValueError(f"Invalid move command: {command!r}")
    faces = [token[0] for token in command.split("+")]
    if len(faces) != len(set(faces)):
        raise ValueError(f"Face repeated in move command: {command!r}")


# Simulates motor movements without physical hardware
class SimulatedMotorController:
    def __init__(self):
        self.move_delay = 0.5  # Simulated motor movement time

    def move(self, command):
        validate_command(command)

        # Display the requested motor movement
        print(f"[MOTOR] Executing: {command}")

        # Simulate waiting for motor completion
        time.sleep(self.move_delay)

        # Simulate Arduino completion acknowledgement
        print("[MOTOR] DONE")
        return True

    def close(self):
        pass


class ArduinoMotorController:
    """Sends one move at a time to the Arduino and waits for ACK, then DONE.

    connection: any object with write(bytes) and readline() -> bytes, such as a
    pyserial Serial opened with a short read timeout. Use ArduinoMotorController.open()
    to create one from a serial port name.
    """

    def __init__(self, connection, ack_timeout=1.0, done_timeout=10.0, verbose=False):
        self.connection = connection
        self.ack_timeout = ack_timeout      # Seconds to wait for ACK after sending
        self.done_timeout = done_timeout    # Seconds to wait for DONE after ACK
        self.verbose = verbose
        self.command_id = 0
        self._partial = b""
        # After an error the Arduino may still be finishing a move or have stale
        # replies queued, so the next move resynchronizes with PING first.
        self._needs_resync = False

    @classmethod
    def open(cls, port, baud=DEFAULT_BAUD, boot_timeout=3.0, **kwargs):
        """Open the serial port and wait until the Arduino answers PING.

        port may be "auto" to find the Arduino on USB by its vendor ID.
        """
        import serial  # pip install pyserial

        port = resolve_port(port)
        # A short read timeout lets our own deadlines decide when to give up
        connection = serial.Serial(port, baud, timeout=0.05, write_timeout=1.0)
        controller = cls(connection, **kwargs)
        try:
            controller.connect(boot_timeout)
        except Exception:
            connection.close()
            raise
        return controller

    def connect(self, boot_timeout=3.0):
        """Wait for the Arduino to be ready to take commands.

        Opening the USB port resets a Mega, which then prints READY after its
        bootloader (about 2 s). Over the GPIO UART there is no reset, so if READY
        does not arrive we fall back to PING.
        """
        deadline = time.monotonic() + boot_timeout
        while True:
            line = self._read_line(deadline)
            if line is None or line == "READY":
                break
        self._ping()

    def move(self, command):
        validate_command(command)
        if self._needs_resync:
            self._resync()

        # Give each movement a unique command ID
        self.command_id += 1
        command_id = self.command_id

        try:
            self._send(f"MOVE {command_id} {command}")
            self._expect(f"ACK {command_id}", command_id, self.ack_timeout, "ACK")
            self._expect(f"DONE {command_id}", command_id, self.done_timeout, "DONE")
        except Exception:
            self._needs_resync = True
            raise
        return True

    def close(self):
        close = getattr(self.connection, "close", None)
        if close is not None:
            close()

    # ---- internals ----

    def _send(self, message):
        if self.verbose:
            print("[Pi -> Arduino]", message)
        self.connection.write((message + "\n").encode("ascii"))
        flush = getattr(self.connection, "flush", None)
        if flush is not None:
            flush()

    def _read_line(self, deadline):
        """Return the next reply line, or None if the deadline passes.

        Informational lines starting with '#' are printed and skipped.
        """
        while True:
            if b"\n" in self._partial:
                raw, self._partial = self._partial.split(b"\n", 1)
                line = raw.decode("ascii", errors="replace").strip()
                if not line:
                    continue
                if self.verbose:
                    print("[Arduino -> Pi]", line)
                if line.startswith("#"):
                    print("[ARDUINO]", line[1:].strip())
                    continue
                return line

            if time.monotonic() >= deadline:
                return None
            chunk = self.connection.readline()
            if chunk:
                self._partial += chunk

    def _expect(self, expected, command_id, timeout, stage):
        deadline = time.monotonic() + timeout
        line = self._read_line(deadline)
        # After a resync, extra PONGs or a late ACK/DONE for an earlier move
        # can still arrive. They are harmless, so skip them.
        while line is not None and self._is_stale(line, command_id):
            line = self._read_line(deadline)

        if line == expected:
            return
        if line is None:
            raise TimeoutError(
                f"Arduino did not send {stage} for move {command_id} "
                f"within {timeout:g} s.")
        if line.startswith(f"ERR {command_id} ") or line.startswith("ERR 0 "):
            code = line.split(maxsplit=2)[2]
            raise RuntimeError(f"Arduino reported error {code} for move {command_id}.")
        if line == "READY":
            raise RuntimeError(
                "Arduino restarted during a move (power or USB problem). "
                "Check the cube before continuing.")
        raise RuntimeError(f"Unexpected Arduino response: {line}")

    @staticmethod
    def _is_stale(line, command_id):
        if line == "PONG":
            return True
        parts = line.split()
        return (len(parts) == 2 and parts[0] in ("ACK", "DONE")
                and parts[1].isdigit() and int(parts[1]) < command_id)

    def _ping(self, attempts=3, timeout=1.0):
        for _ in range(attempts):
            self._send("PING")
            deadline = time.monotonic() + timeout
            while True:
                line = self._read_line(deadline)
                if line is None:
                    break           # Try another PING
                if line == "PONG":
                    return
                # Ignore stale replies (e.g. a late DONE) while resynchronizing
        raise TimeoutError("Arduino is not responding to PING.")

    def _resync(self):
        # Give an unfinished move time to end, drop stale replies, then PING
        time.sleep(0.2)
        reset = getattr(self.connection, "reset_input_buffer", None)
        if reset is not None:
            reset()
        self._partial = b""
        self._ping()
        self._needs_resync = False


def run_console(port, baud):
    """Type moves to send them one at a time, e.g. "R", "U2", "F+B", "R R' U2"."""
    port = resolve_port(port)
    print(f"Connecting to Arduino on {port} at {baud} baud...")
    motor = ArduinoMotorController.open(port, baud, verbose=True)
    print("Connected. Type moves separated by spaces, or 'q' to quit.")
    try:
        while True:
            try:
                text = input("move> ").strip()
            except EOFError:
                break
            if text.lower() in ("q", "quit", "exit"):
                break
            for command in text.split():
                started = time.monotonic()
                try:
                    motor.move(command)
                    print(f"  {command} finished in {time.monotonic() - started:.2f} s")
                except Exception as error:
                    print(f"  {command} FAILED: {error}")
                    break  # Do not keep moving after an error
    finally:
        motor.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="K.I.R.C. motor controller")
    parser.add_argument("--port", help="serial port, e.g. /dev/ttyACM0 or /dev/serial0, "
                        "or 'auto' to find the Arduino on USB. "
                        "Without it, runs the simulated motor test.")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    args = parser.parse_args()

    if args.port:
        run_console(args.port, args.baud)
    else:
        motor = SimulatedMotorController()
        motor.move("F+B")
        motor.move("R+L'")
        motor.move("F")
        print("\nMotor simulation test PASSED!")
