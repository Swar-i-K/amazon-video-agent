import numpy as np

from adagent.overlay import Overlay


def test_overlay_clips_at_right_and_bottom_frame_edges():
    frame = np.zeros((6, 8, 3), dtype=np.uint8)
    prem = np.full((4, 5, 3), 120.0, dtype=np.float32)
    inv = np.zeros((4, 5, 1), dtype=np.float32)
    overlay = Overlay(0.0, 2.0, 6, 4, prem, inv, fade=0.25)

    overlay.apply(frame, 1.0)

    assert np.all(frame[4:6, 6:8] == 120)
    assert np.all(frame[:4] == 0)
    assert np.all(frame[:, :6] == 0)


def test_overlay_clips_negative_left_and_top_coordinates():
    frame = np.zeros((5, 5, 3), dtype=np.uint8)
    prem = np.full((4, 4, 3), 90.0, dtype=np.float32)
    inv = np.zeros((4, 4, 1), dtype=np.float32)
    overlay = Overlay(0.0, 2.0, -2, -1, prem, inv, fade=0.25)

    overlay.apply(frame, 1.0)

    assert np.all(frame[:3, :2] == 90)
    assert np.all(frame[3:, :] == 0)
    assert np.all(frame[:, 2:] == 0)


def test_overlay_outside_frame_is_ignored():
    frame = np.zeros((5, 5, 3), dtype=np.uint8)
    prem = np.full((2, 2, 3), 90.0, dtype=np.float32)
    inv = np.zeros((2, 2, 1), dtype=np.float32)
    overlay = Overlay(0.0, 2.0, 8, 8, prem, inv, fade=0.25)

    overlay.apply(frame, 1.0)

    assert np.all(frame == 0)
