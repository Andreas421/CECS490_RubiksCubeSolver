"""Exercise scan/solve boundaries and the real Qt worker wiring without hardware."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from kirc.scanning import PHASE_1, PHASE_2
from kirc.ui.worker import RobotWorker
from kirc.ui.window import MainWindow


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


class RecordingMotor:
    def __init__(self):
        self.commands = []

    def move(self, command):
        self.commands.append(command)
        return True

    def close(self):
        pass


def test_scan_prepares_solution_and_waits_for_separate_solve(app, monkeypatch):
    monkeypatch.setattr("kirc.ui.worker.random.choices", lambda *a, **kw: ["F", "R", "L", "B"])
    worker = RobotWorker(demo=True)
    motor = worker.motor = RecordingMotor()
    states, photos = [], []
    worker.state.connect(lambda *state: states.append(state))
    worker.photos.connect(photos.append)
    worker.scan()
    scan_moves = [command for command, _ in PHASE_1 + PHASE_2 if command]
    assert motor.commands == scan_moves
    assert photos[-1] == 12
    prepared = worker.moves.copy()
    assert prepared and states[-1] == (False, True, True)
    # Only this explicit second command is allowed to execute solution moves.
    worker.solve()
    assert motor.commands == scan_moves + prepared
    assert not worker.moves and states[-1] == (False, True, False)
    worker.solve()
    assert motor.commands == scan_moves + prepared


def test_preview_only_cannot_run_motor_scan(app):
    worker = RobotWorker(demo=False)
    worker.camera = object()  # Present camera, deliberately no controller.
    errors = []
    worker.status.connect(lambda message, error: errors.append((message, error)))
    worker.scan()
    assert not worker._can_scan() and not worker.moves
    assert errors[-1][1] and "motors" in errors[-1][0]


def test_failed_job_and_stop_clear_displayed_solution(app):
    worker = RobotWorker(demo=True)
    results = []
    worker.solution.connect(lambda moves, current: results.append((moves, current)))
    worker.moves = ["R"]
    def fail():
        raise RuntimeError("capture failed")
    worker._run(fail)
    assert not worker.moves and results[-1] == ([], -1)
    worker.moves = ["F"]
    worker.stop_event.set()
    worker.scan()
    assert not worker.moves and results[-1] == ([], -1)


def wait_until(predicate):
    for _ in range(300):
        if predicate():
            return
        QTest.qWait(10)
    assert predicate(), "Qt worker did not finish within 3 seconds"


def test_buttons_run_scanner_and_solver_on_worker_thread(app, monkeypatch):
    monkeypatch.setattr("kirc.ui.worker.random.choices", lambda *a, **kw: ["F", "R", "L", "B"])
    window = MainWindow(demo=True)
    motor = RecordingMotor()
    window.worker.motor = motor
    try:
        window.show()
        wait_until(lambda: not window.busy)
        assert window.scan_button.isEnabled()
        assert not window.solve_button.isEnabled()
        QTest.mouseClick(window.scan_button, Qt.LeftButton)
        wait_until(lambda: not window.busy and bool(window.worker.moves))
        assert window.photo_label.text() == "Photos: 12/12"
        scan_commands = motor.commands.copy()
        assert len(scan_commands) == 14  # No automatic solve after scanning.
        prepared = window.worker.moves.copy()
        assert window.solve_button.isEnabled()
        QTest.mouseClick(window.solve_button, Qt.LeftButton)
        wait_until(lambda: not window.busy)
        assert motor.commands == scan_commands + prepared
        assert not window.solve_button.isEnabled()
    finally:
        window.close()
    assert not window.worker_thread.isRunning()
