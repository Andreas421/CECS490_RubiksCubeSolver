from kirc.hardware.motors import ArduinoMotorController
from kirc.scanning import ScanEngine, SimulatedCamera
from kirc.cube.tracker import FaceletTracker  # NEW

# Simulates the Arduino serial connection: ACK when a move arrives, then DONE
class FakeArduinoSerial:
    def __init__(self):
        self.last_command_id = None
        self.replies = []

    def write(self, data):
        message = data.decode("ascii").strip()
        print("[Pi -> Arduino]", message)

        parts = message.split()
        if parts[0] == "PING":
            self.replies.append("PONG")
        elif parts[0] == "MOVE":
            # Extract command ID from MOVE instruction
            self.last_command_id = parts[1]
            self.replies += [f"ACK {parts[1]}", f"DONE {parts[1]}"]

    def readline(self):
        if not self.replies:
            return b""  # Nothing to read yet (serial timeout)
        response = self.replies.pop(0)
        print("[Arduino -> Pi]", response)
        return (response + "\n").encode("ascii")


# Simulate incorrect Arduino responses: replies with the given lines in order,
# then stays silent
class FaultyArduinoSerial:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.last_message = None

    def write(self, data):
        # Record the command sent by Raspberry Pi
        self.last_message = data.decode("ascii").strip()

    def readline(self):
        if not self.responses:
            return b""
        return self.responses.pop(0).encode("ascii")


def fast_controller(connection):
    """Short timeouts so the failure tests run quickly."""
    return ArduinoMotorController(connection, ack_timeout=0.2, done_timeout=0.2)


# NEW - Test communication
def test_protocol_and_scan():
    connection = FakeArduinoSerial()
    motor = ArduinoMotorController(connection)

    assert motor.move("F+B")
    assert motor.move("R+L'")
    assert motor.move("F")


    # NEW - Test Arduino communication with full scanning engine
    for restore in [False, True]:

        # NEW - Create fresh virtual Arduino and camera
        connection = FakeArduinoSerial()
        motor = ArduinoMotorController(connection)
        camera = SimulatedCamera()

        # NEW - Connect Arduino-style motor controller to ScanEngine
        engine = ScanEngine(
            motor,
            camera,
            restore_original_state=restore
        )

        # NEW - Run full scanning process
        cube_string = engine.run_scan()

        # NEW - Determine expected results for each mode
        expected_stages = 20 if restore else 14
        expected_turns = 34 if restore else 25

        # NEW - Verify motor commands and acknowledgments
        assert motor.command_id == expected_stages
        assert connection.last_command_id == str(expected_stages)

        # NEW - Verify scanning results
        assert engine.motor_stages == expected_stages
        assert engine.face_turns == expected_turns
        assert engine.photo_count == 12
        assert len(engine.observed_colors) == 48
        assert len(cube_string) == 54

        print(f"\nArduino scan test (restore={restore}): PASSED")


    # Test incorrect acknowledgment ID
    connection = FaultyArduinoSerial("DONE 999\n")
    motor = fast_controller(connection)

    try:
        motor.move("F")
        raise AssertionError("Incorrect ACK was accepted")
    except RuntimeError as error:
        print("Incorrect ACK test: PASSED")


    # Test missing Arduino response
    connection = FaultyArduinoSerial()
    motor = fast_controller(connection)

    try:
        motor.move("R")
        raise AssertionError("Timeout was not detected")
    except TimeoutError as error:
        print("Communication timeout test: PASSED")


    # Test Arduino error instead of ACK (e.g. rejected command)
    connection = FaultyArduinoSerial("ERR 1 BADMOVE\n")
    motor = fast_controller(connection)

    try:
        motor.move("B")
        raise AssertionError("Motor error was accepted")
    except RuntimeError as error:
        assert "BADMOVE" in str(error)
        print("Arduino error response test: PASSED")

    # Test ACK received but the move never finishes
    connection = FaultyArduinoSerial("ACK 1\n")
    motor = fast_controller(connection)

    try:
        motor.move("U")
        raise AssertionError("Missing DONE was accepted")
    except TimeoutError as error:
        assert "DONE" in str(error)
        print("Missing DONE test: PASSED")

    # Test driver fault during the move
    connection = FaultyArduinoSerial("ACK 1\n", "ERR 1 FAULT\n")
    motor = fast_controller(connection)

    try:
        motor.move("D2")
        raise AssertionError("Driver fault was accepted")
    except RuntimeError as error:
        assert "FAULT" in str(error)
        print("Driver fault test: PASSED")

    # Test Arduino reset in the middle of a move
    connection = FaultyArduinoSerial("ACK 1\n", "READY\n")
    motor = fast_controller(connection)

    try:
        motor.move("L")
        raise AssertionError("Arduino reset was accepted")
    except RuntimeError as error:
        assert "restarted" in str(error)
        print("Arduino reset test: PASSED")

    # Test reply split across two serial reads and '#' info lines being skipped
    connection = FaultyArduinoSerial("# info\n", "AC", "K 1\nDONE 1\n")
    motor = fast_controller(connection)
    assert motor.move("R'")
    print("Partial line test: PASSED")

    # Test invalid commands are rejected before anything is sent
    for bad in ["X", "R3", "R+R", "r", "F B", "", "F+"]:
        connection = FakeArduinoSerial()
        motor = fast_controller(connection)
        try:
            motor.move(bad)
            raise AssertionError(f"Invalid command accepted: {bad!r}")
        except ValueError:
            pass
        assert connection.last_command_id is None
    print("Invalid command test: PASSED")

    # Test next move resynchronizes with PING after an error
    connection = FakeArduinoSerial()
    motor = fast_controller(connection)
    connection.replies = ["DONE 999"]          # Stale reply makes move 1 fail
    try:
        motor.move("F")
        raise AssertionError("Stale reply was accepted")
    except RuntimeError:
        pass
    connection.replies = []
    assert motor.move("B")                     # PING, PONG, then MOVE 2
    assert connection.last_command_id == "2"
    print("Resync after error test: PASSED")

    # Test leftover PONGs and late replies from an earlier move are skipped
    connection = FakeArduinoSerial()
    motor = fast_controller(connection)
    motor.command_id = 5
    connection.replies = ["PONG", "DONE 4"]    # Queued before the real ACK/DONE
    assert motor.move("R")
    print("Stale reply skip test: PASSED")


    print("\nArduino communication test PASSED!")


    # NEW - Verify scanner stops after incorrect Arduino ACK
    connection = FaultyArduinoSerial("DONE 999\n")
    motor = fast_controller(connection)
    camera = SimulatedCamera()

    engine = ScanEngine(
        motor,
        camera,
        restore_original_state=True
    )

    try:
        engine.run_scan()
        raise AssertionError("Scanning continued after motor error")
    except RuntimeError:
        print("ScanEngine motor error handling: PASSED")

    # NEW - Confirm no movements were recorded
    assert engine.motor_stages == 0
    assert engine.face_turns == 0

    # NEW - Initial camera capture should still be saved
    assert engine.photo_count == 1

    # NEW - Tracker must remain at its original position
    original_tracker = FaceletTracker()
    assert engine.tracker.positions == original_tracker.positions

    # NEW - Confirm only the first motor command was sent
    assert connection.last_message == "MOVE 1 F+B"

    print("Tracker synchronization test: PASSED")



if __name__ == "__main__":
    test_protocol_and_scan()
