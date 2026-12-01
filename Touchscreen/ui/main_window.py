from pathlib import Path

from PyQt5.QtCore import QMetaObject, Qt, QThread, pyqtSignal
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QMainWindow, QPushButton, QShortcut, QVBoxLayout, QWidget
)

from robot_worker import RobotWorker
from ui.camera_view import CameraView

CUBE_IMAGE = Path(__file__).resolve().parent.parent / "assets" / "cube.jpg"

STYLE = """
QWidget { background: #151b23; color: #f2f5f8; font-size: 17px; }
QLabel#status { font-size: 19px; font-weight: bold; }
QLabel#status[error="true"] { color: #ff8078; }
QLabel#hint { color: #9fb0c3; font-size: 15px; }
QPushButton { border: none; border-radius: 8px; font-size: 22px; font-weight: bold; }
QPushButton[role="scan"] { background: #2463d6; }
QPushButton[role="solve"] { background: #1c7d4d; }
QPushButton[role="stop"] { background: #c93434; }
QPushButton[role]:pressed { background: #0b0f14; }
QPushButton[role]:disabled { background: #29323d; color: #778596; }
"""


class MainWindow(QMainWindow):
    scan_requested = pyqtSignal()
    solve_requested = pyqtSignal()

    def __init__(self, demo=True, motor_port=None):
        super().__init__()
        self.setWindowTitle("K.I.R.C." + (" (Demo)" if demo else ""))
        self.setMinimumSize(800, 480)
        self.resize(800, 480)
        self.setStyleSheet(STYLE)
        self.busy = True

        self.camera_view = CameraView(demo)
        self.status_label = self._label("Starting...", "status")
        self.photo_label = self._label("Photos: 0/12")
        self.solution_label = self._label("Scan the cube to find a solution.")
        hint = self._label("Load cube:\nWHITE on top\nGREEN in front", "hint")

        self.scan_button = self._button("SCAN", "scan")
        self.solve_button = self._button("SOLVE", "solve")
        self.stop_button = self._button("STOP", "stop")

        side = QVBoxLayout()
        side.setSpacing(8)
        self.status_label.setFixedHeight(96)
        side.addWidget(self.status_label)
        side.addWidget(self.photo_label)
        side.addWidget(hint)
        for button in (self.scan_button, self.solve_button, self.stop_button):
            button.setMinimumHeight(58)
            side.addWidget(button, 1)

        grid = QGridLayout()
        grid.setContentsMargins(10, 10, 10, 10)
        grid.setSpacing(10)
        grid.addWidget(self.camera_view, 0, 0)
        grid.addLayout(side, 0, 1)
        self.solution_label.setFixedHeight(64)
        cube_image = QLabel()
        cube_image.setPixmap(QPixmap(str(CUBE_IMAGE)))
        cube_image.setScaledContents(True)
        cube_image.setFixedSize(67, 64)
        bottom = QHBoxLayout()
        bottom.addWidget(self.solution_label, 1)
        bottom.addWidget(cube_image)
        grid.addLayout(bottom, 1, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnMinimumWidth(1, 220)
        # Keep long messages from resizing the camera view
        for widget in (self.status_label, self.photo_label, hint, self.scan_button,
                       self.solve_button, self.stop_button):
            widget.setFixedWidth(220)

        page = QWidget()
        page.setLayout(grid)
        self.setCentralWidget(page)

        # The worker owns the camera and motors. Signals safely update the UI.
        self.worker_thread = QThread(self)
        self.worker = RobotWorker(demo, motor_port)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.start)
        self.scan_requested.connect(self.worker.scan)
        self.solve_requested.connect(self.worker.solve)
        self.worker.frame.connect(self.camera_view.set_frame)
        self.worker.colors.connect(self.camera_view.set_colors)
        self.worker.status.connect(self.show_status)
        self.worker.photos.connect(
            lambda count: self.photo_label.setText(f"Photos: {count}/12"))
        self.worker.solution.connect(self.show_solution)
        self.worker.state.connect(self.update_buttons)

        self.scan_button.clicked.connect(lambda: self.begin(self.scan_requested))
        self.solve_button.clicked.connect(lambda: self.begin(self.solve_requested))
        self.stop_button.clicked.connect(self.stop)
        # No on-screen exit. Ctrl+Q is for maintenance with a keyboard.
        QShortcut("Ctrl+Q", self, activated=self.close)

        self.update_buttons(True, False, False)
        self.stop_button.setEnabled(False)
        self.worker_thread.start()

    def _label(self, text, name=""):
        label = QLabel(text)
        label.setObjectName(name)
        label.setWordWrap(True)
        return label

    def _button(self, text, name):
        button = QPushButton(text)
        button.setProperty("role", name)
        button.setFocusPolicy(Qt.NoFocus)
        return button

    def begin(self, request):
        if self.busy:
            return
        # Lock the buttons now so a double tap cannot start two jobs
        self.worker.stop_event.clear()
        self.update_buttons(True, False, False)
        request.emit()

    def stop(self):
        self.worker.request_stop()
        self.stop_button.setEnabled(False)
        self.show_status("Stopping after current step...", False)

    def update_buttons(self, busy, can_scan, can_solve):
        self.busy = busy
        self.scan_button.setEnabled(not busy and can_scan)
        self.solve_button.setEnabled(not busy and can_solve)
        self.stop_button.setEnabled(busy and not self.worker.stop_event.is_set())

    def show_status(self, message, is_error):
        self.status_label.setText(message)
        self.status_label.setToolTip(message)
        self.status_label.setProperty("error", is_error)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def show_solution(self, moves, current):
        if not moves:
            self.solution_label.setText("No solution loaded.")
            return
        self.solution_label.setText(" ".join(
            f'<b style="color:#ffd166">[{move}]</b>' if index == current else move
            for index, move in enumerate(moves)
        ))

    def closeEvent(self, event):
        if self.worker_thread.isRunning():
            # Let the current step finish, then release the camera
            self.worker.request_stop()
            QMetaObject.invokeMethod(
                self.worker, "shutdown", Qt.BlockingQueuedConnection)
            self.worker_thread.quit()
            self.worker_thread.wait()
        event.accept()
