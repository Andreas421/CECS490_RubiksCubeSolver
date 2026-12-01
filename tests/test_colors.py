"""Check the camera-to-detector BGR convention using all six sticker colors."""
import cv2
import numpy as np
import pytest

from kirc.camera.colors import read_grid


@pytest.mark.parametrize("color,hsv", [
    ("white", (0, 0, 240)), ("red", (3, 220, 220)),
    ("green", (60, 220, 200)), ("blue", (110, 220, 200)),
    ("yellow", (27, 220, 230)), ("orange", (15, 220, 230)),
    ("unknown", (0, 0, 0)),
])
def test_bgr_frame_classifies_all_nine_cells(color, hsv):
    source = np.full((480, 640, 3), hsv, dtype=np.uint8)
    frame = cv2.cvtColor(source, cv2.COLOR_HSV2BGR)
    assert read_grid(frame, draw_preview=False) == [[color] * 3 for _ in range(3)]
