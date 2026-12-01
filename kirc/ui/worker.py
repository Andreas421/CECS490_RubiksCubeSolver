"""Runs the camera, scanner and solver on one background thread."""
import random
import re
import threading

from PyQt5.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage

from kirc.hardware.motors import ArduinoMotorController, SimulatedMotorController
from kirc.scanning import ScanEngine, SimulatedCamera

PREVIEW_MS = 100  # About 10 frames per second, to keep CPU use low
RETRY_MS = 5000   # Wait between camera reconnection attempts
MOVE_PATTERN = re.compile(r"[URFDLB](?:2|')?")


class Stopped(Exception):
    """Not a RuntimeError, so ScanEngine will not retry it as a camera error."""


def parse_solution(result):
    """Convert solve_cube() output to moves, rejecting its error messages."""
    if result == "Cube is already solved.":
        return []
    moves = result.split()
    if not moves or not all(MOVE_PATTERN.fullmatch(move) for move in moves):
        raise RuntimeError("No valid solution. Check the cube and scan again.")
    return moves


class PreviewCapture:
    """Shows the frames the scanner reads, so the camera is only opened once."""

    def __init__(self, capture, on_frame):
        self.capture = capture
        self.on_frame = on_frame

    def read(self):
        success, frame = self.capture.read()
        if success:
            self.on_frame(frame)
        return success, frame

    def __getattr__(self, name):
        return getattr(self.capture, name)


class StoppableMotor:
    """Checks for a stop request before each move."""

    def __init__(self, motor, check_stop):
        self.motor = motor
        self.check_stop = check_stop

    def move(self, command):
        self.check_stop()
        return self.motor.move(command)


class StoppableCamera:
    """Checks for a stop request before each photo."""

    def __init__(self, camera, check_stop, on_colors):
        self.camera = camera
        self.check_stop = check_stop
        self.on_colors = on_colors

    def capture(self, visible):
        self.check_stop()
        colors = self.camera.capture(visible)
        self.on_colors(colors)
        return colors


class RobotWorker(QObject):
    frame = pyqtSignal(QImage)
    colors = pyqtSignal(list)           # Simulated stickers (demo only)
    status = pyqtSignal(str, bool)      # Message, is_error
    photos = pyqtSignal(int)
    solution = pyqtSignal(list, int)    # Moves, current move (-1 = none)
    state = pyqtSignal(bool, bool, bool)  # Busy, can_scan, can_solve

    def __init__(self, demo=True, motor_port=None):
        super().__init__()
        self.demo = demo
        # Camera mode only drives real motors when a serial port is given
        # (main.py --port). The Arduino is connected in start(), on this thread.
        self.motor_port = None if demo else motor_port
        self.motor = SimulatedMotorController() if demo else None
        self.camera = None
        self.timer = None
        self.retry_timer = None
        self.moves = []
        self.stop_event = threading.Event()

    @pyqtSlot()
    def start(self):
        if self.demo:
            self.status.emit("Demo ready", False)
            self._send_state()
        else:
            self._connect_motors()
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._preview)
            self.retry_timer = QTimer(self)
            self.retry_timer.setSingleShot(True)
            self.retry_timer.timeout.connect(self._open_camera)
            self._open_camera()

    def _open_camera(self):
        try:
            from kirc.camera.real_camera import OpenCVCamera

            self.camera = OpenCVCamera()
            self.camera.cap = PreviewCapture(self.camera.cap, self._show_frame)
            self.timer.start(PREVIEW_MS)
            message = "Camera ready"
            if self.motor is None:
                message += ". Motors not connected."
                if self.motor_port is not None:
                    message += f" Check the Arduino on {self.motor_port} and restart."
            self.status.emit(message, False)
            self._send_state()
        except Exception as error:
            self._camera_failed(error)

    def _connect_motors(self):
        if self.motor_port is None:
            return
        try:
            self.motor = ArduinoMotorController.open(self.motor_port)
        except Exception as error:
            self.motor = None
            print(f"Arduino connection failed on {self.motor_port}: {error}")

    def _camera_failed(self, error):
        # There is no on-screen exit, so recover without restarting the app
        self.timer.stop()
        self._close_camera()
        self.moves = []
        self.solution.emit([], -1)
        self.frame.emit(QImage())  # Do not leave an old image on screen
        self.status.emit(f"Camera error: {error}. Retrying...", True)
        self._send_state()
        self.retry_timer.start(RETRY_MS)

    def request_stop(self):
        """Safe to call from the UI thread. The current move still finishes."""
        self.stop_event.set()

    @pyqtSlot()
    def scan(self):
        self._run(self._scan)

    @pyqtSlot()
    def solve(self):
        self._run(self._solve)

    @pyqtSlot()
    def shutdown(self):
        if self.timer is not None:
            self.timer.stop()
            self.retry_timer.stop()
        self._close_camera()
        motor, self.motor = self.motor, None
        if motor is not None:
            try:
                motor.close()
            except Exception as error:
                print("Error closing motors:", error)

    def _can_scan(self):
        return self.motor is not None and (self.demo or self.camera is not None)

    def _send_state(self, busy=False):
        can_scan = self._can_scan()
        self.state.emit(busy, can_scan, can_scan and bool(self.moves))

    def _run(self, job):
        self._send_state(busy=True)
        try:
            self._check_stop()
            job()
        except Stopped:
            self.moves = []
            self.solution.emit([], -1)
            self.status.emit("Stopped. Check the cube, then scan again.", True)
        except Exception as error:
            self.moves = []
            self.solution.emit([], -1)
            self.status.emit(f"Error: {error}", True)
        finally:
            self._send_state()

    def _check_stop(self):
        if self.stop_event.is_set():
            raise Stopped()

    def _scan(self):
        self.moves = []
        self.solution.emit([], -1)
        self.photos.emit(0)
        if not self._can_scan():
            raise RuntimeError("The camera or motors are not connected.")

        # Import before moving anything, so a missing package fails safely
        from kirc.cube.solver import solve_cube

        camera = self.camera
        if self.demo:
            camera = SimulatedCamera(random.choices("FRBL", k=12))

        engine = ScanEngine(
            StoppableMotor(self.motor, self._check_stop),
            StoppableCamera(camera, self._check_stop, self._show_colors),
            status_callback=lambda message: self._scan_status(engine, message),
        )
        cube = engine.run_scan()
        self._check_stop()
        self.status.emit("Calculating solution", False)
        moves = parse_solution(solve_cube(cube))
        self._check_stop()

        self.moves = moves
        self.solution.emit(moves, -1)
        self.status.emit(
            f"Ready to solve: {len(moves)} moves" if moves
            else "Cube is already solved", False
        )

    def _solve(self):
        # A solution can only be used once, even if it fails partway through
        moves, self.moves = self.moves, []
        if not moves or not self._can_scan():
            raise RuntimeError("Scan the cube first.")

        motor = StoppableMotor(self.motor, self._check_stop)
        for index, move in enumerate(moves):
            self._check_stop()
            self.solution.emit(moves, index)
            self.status.emit(f"Move {index + 1}/{len(moves)}: {move}", False)
            if not motor.move(move):
                raise RuntimeError(f"Motor movement failed: {move}")

        self.solution.emit(moves, -1)
        self.status.emit(
            "Demo finished (no real motors moved)" if self.demo
            else "Moves finished. Check that the cube is solved.", False
        )

    def _scan_status(self, engine, message):
        self.photos.emit(engine.photo_count)
        if not self.stop_event.is_set():
            self.status.emit(message, False)

    def _show_colors(self, colors):
        if self.demo:
            self.colors.emit(colors)

    def _show_frame(self, frame):
        # Picamera2's "RGB888" frames are in BGR order, as OpenCV expects
        height, width = frame.shape[:2]
        data = frame.tobytes()
        image = QImage(data, width, height, width * 3, QImage.Format_BGR888)
        self.frame.emit(image.copy())  # The copy owns its pixel data

    def _preview(self):
        try:
            success, _ = self.camera.cap.read()
            if not success:
                raise RuntimeError("Failed to read camera frame")
        except Exception as error:
            self._camera_failed(error)

    def _close_camera(self):
        camera, self.camera = self.camera, None
        if camera is not None:
            try:
                camera.close()
            except Exception as error:
                print("Error closing camera:", error)
