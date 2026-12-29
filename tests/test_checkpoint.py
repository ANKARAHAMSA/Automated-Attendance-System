import numpy as np
import pytest
from conftest import make_face, person_vector

from attendance.vision.checkpoint import Checkpoint, Checks
from attendance.vision.faces import DetectedFace, Gallery

ASHA, BEN, STRANGER = 1, 2, 9


class Door:
    """Plays frames at five per second."""

    def __init__(self, liveness=True, id_check="off", direction="left"):
        gallery = Gallery()
        gallery.replace([(who, person_vector(who).tobytes()) for who in (ASHA, BEN)])
        self.badge = None
        self.card = False
        self.now = 100.0
        self.checks = Checks(0.5, liveness, id_check)
        self.checkpoint = Checkpoint(
            gallery, lambda _: self.badge, lambda _: self.card, lambda: direction
        )

    def show(self, who, turn=0.0, frames=1, **face):
        views = []
        for _ in range(frames):
            self.now += 0.2
            faces = [make_face(turn, **face)] if who else []
            embed = lambda _: person_vector(who)  # noqa: E731
            views.append(self.checkpoint.update(None, faces, embed, self.checks, self.now))
        self.views = views
        return views[-1]


def test_empty_doorway():
    assert Door().show(None).step == "idle"


def test_accepted_once_after_turning_the_right_way():
    door = Door()
    assert door.show(ASHA, frames=2).step == "matching"
    view = door.show(ASHA)
    assert (view.step, view.turn, view.person_id) == ("liveness", "left", ASHA)
    view = door.show(ASHA, turn=0.4, frames=3)
    assert (view.step, view.accepted) == ("done", True)
    # Standing there afterwards must not record them again.
    door.show(ASHA, frames=60)
    assert not any(v.accepted for v in door.views)
    assert door.views[-1].step == "done"


@pytest.mark.parametrize("turn", [0.0, 0.1, -0.4])
def test_photo_or_wrong_turn_is_refused(turn):
    door = Door()
    door.show(ASHA, frames=3)
    door.show(ASHA, turn=turn, frames=62)
    failed = [v for v in door.views if v.step == "failed"]
    assert failed[0].problem == "liveness_failed" and failed[0].alert
    assert not any(v.accepted for v in door.views)


def test_someone_else_cannot_finish_the_turn():
    door = Door()
    door.show(ASHA, frames=3)
    assert door.show(BEN, turn=0.4, frames=6).step != "done"
    # Nor by standing beside the first person.
    door = Door()
    door.show(ASHA, frames=3)
    assert door.show(BEN, turn=0.4, frames=6, x=450).step != "done"


def test_a_long_gap_starts_again():
    door = Door()
    door.show(ASHA, frames=3)
    door.now += 5
    assert door.show(ASHA, turn=0.4, frames=3).step == "matching"


def test_stranger_raises_one_alert_a_minute():
    door = Door()
    door.show(STRANGER, frames=200)  # 40 seconds
    assert door.views[-1].step == "unknown"
    assert sum(v.alert for v in door.views) == 1
    door.show(STRANGER, frames=200)
    assert sum(v.alert for v in door.views) == 1


def test_badge_must_belong_to_the_face():
    door = Door(liveness=False, id_check="badge")
    assert door.show(ASHA, frames=3).step == "id"
    door.badge = BEN
    view = door.show(ASHA)
    assert (view.step, view.problem, view.accepted) == ("failed", "wrong_badge", False)

    door = Door(liveness=False, id_check="badge")
    door.show(ASHA, frames=3)
    door.show(None)  # the badge covers their face for a moment
    door.badge = ASHA
    assert door.show(None).accepted


def test_no_id_times_out_and_does_not_flood_alerts():
    door = Door(liveness=False, id_check="model")
    door.show(ASHA, frames=250)  # 50 seconds, long enough for two rounds
    assert sum(v.step == "failed" and v.problem == "no_id" for v in door.views) > 1
    assert sum(v.alert for v in door.views) == 1
    door.card = True
    door.show(ASHA, frames=25)
    assert any(v.accepted for v in door.views)


def test_unsure_landmarks_do_not_count_as_a_turn():
    door = Door()
    door.show(ASHA, frames=3)
    door.show(ASHA, turn=0.4, frames=20, sure=0.85)
    assert not any(v.accepted for v in door.views)


def test_looking_down_is_not_being_a_stranger():
    door = Door()
    door.show(STRANGER, frames=60, nose=248)
    assert not any(v.step == "unknown" for v in door.views)


def test_face_must_be_close_enough():
    assert Door().show(ASHA, width=50).step == "closer"


def test_turning_a_flat_photo_does_not_look_like_a_head_turn():
    """However a flat picture is held, its nose stays on the line between eyes and mouth."""
    raw = make_face(0.05).raw
    for roll in np.radians([-40, 0, 25, 50]):
        for axis in np.radians([0, 45, 90, 135]):
            spin = np.array([[np.cos(roll), -np.sin(roll)], [np.sin(roll), np.cos(roll)]])
            tilt = np.array([[np.cos(axis), -np.sin(axis)], [np.sin(axis), np.cos(axis)]])
            view = spin @ tilt @ np.diag([0.5, 1]) @ tilt.T
            row = raw.copy()
            row[4:14] = (raw[4:14].reshape(5, 2) @ view.T).ravel()
            assert DetectedFace(row).turn == pytest.approx(0.05, abs=1e-3)
