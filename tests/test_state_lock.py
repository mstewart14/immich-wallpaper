"""Tests for the rotation-state lock and the races it prevents.

Each race is replayed step by step in the order it happens in real life:
a rotation is claimed, something else changes the state while the photos
download, then the rotation stores its result.
"""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import desktops
import rotate
import settings

CONFIG = {"immich_url": "http://x", "api_key": "k", "keep_count": 3}


class StateRaceTests(unittest.TestCase):
    def setUp(self):
        images = tempfile.TemporaryDirectory()
        self.addCleanup(images.cleanup)
        self.images = Path(images.name)
        for patch in (
                mock.patch.object(settings, "IMAGES_DIR", self.images),
                mock.patch.object(desktops, "supports_monitor_wallpapers",
                                  return_value=False),
                mock.patch.object(desktops, "set_wallpaper",
                                  return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)
        settings.save_state(dict(settings.DEFAULT_STATE))
        self.addCleanup(settings.STATE_PATH.unlink, missing_ok=True)

    def entry(self, name):
        path = self.images / f"{name}.jpg"
        path.write_bytes(b"x")
        return {"kind": "single", "path": str(path), "assets": [],
                "size_bytes": 1, "created_at": 0}

    def rotation(self, name, force=False):
        """Claim a rotation; return a function that finishes it."""
        self.assertTrue(rotate._claim_rotation(CONFIG, force))
        entry = self.entry(name)
        return lambda: rotate._store_rotation(CONFIG, entry, force)

    def test_a_pause_pressed_mid_rotation_is_kept(self):
        finish = self.rotation("new")
        settings.set_paused(True)            # the tray, while downloading
        finish()
        state = settings.load_state()
        self.assertTrue(state["paused"])
        self.assertEqual(state["history"], [])
        self.assertFalse((self.images / "new.jpg").exists())

    def test_a_forced_rotation_keeps_the_pause_but_is_stored(self):
        finish = self.rotation("new", force=True)
        settings.set_paused(True)
        finish()
        state = settings.load_state()
        self.assertTrue(state["paused"])
        self.assertEqual(len(state["history"]), 1)

    def test_a_step_back_mid_rotation_is_kept(self):
        for name in ("a", "b"):
            self.rotation(name, force=True)()
        state = settings.load_state()
        state["last_run"] = 0                # the periodic rotation is due
        settings.save_state(state)
        finish = self.rotation("c")
        self.assertTrue(rotate.navigate(-1))       # the tray: back to "a"
        finish()
        state = settings.load_state()
        shown = state["history"][state["position"]]
        self.assertEqual(Path(shown["path"]).name, "a.jpg")
        self.assertEqual([Path(e["path"]).name for e in state["history"]],
                         ["a.jpg", "b.jpg", "c.jpg"])

    def test_overlapping_rotations_both_land_and_leave_no_orphans(self):
        for name in ("a", "b", "c"):
            self.rotation(name, force=True)()
        first = self.rotation("d", force=True)
        second = self.rotation("e", force=True)
        first()
        second()
        history = settings.load_state()["history"]
        self.assertEqual([Path(e["path"]).name for e in history],
                         ["c.jpg", "d.jpg", "e.jpg"])
        on_disk = sorted(path.name for path in self.images.iterdir())
        self.assertEqual(on_disk, ["c.jpg", "d.jpg", "e.jpg"])

    def test_a_failure_keeps_changes_made_meanwhile(self):
        self.assertTrue(rotate._claim_rotation(CONFIG, force=False))
        settings.set_paused(True)
        rotate._record_failure("server down")
        state = settings.load_state()
        self.assertTrue(state["paused"])
        self.assertEqual(state["last_error"], "server down")

    def test_only_one_caller_finds_a_rotation_due(self):
        self.assertTrue(rotate._claim_rotation(CONFIG, force=False))
        self.assertFalse(rotate._claim_rotation(CONFIG, force=False))
        self.assertTrue(rotate._claim_rotation(CONFIG, force=True))


class StateLockTests(unittest.TestCase):
    def setUp(self):
        settings.save_state(dict(settings.DEFAULT_STATE))
        self.addCleanup(settings.STATE_PATH.unlink, missing_ok=True)

    def test_a_writer_waits_for_the_lock(self):
        done = threading.Event()

        def pause():
            settings.set_paused(True)
            done.set()

        with settings.state_lock():
            writer = threading.Thread(target=pause, daemon=True)
            writer.start()
            self.assertFalse(done.wait(0.3))
            self.assertFalse(settings.load_state()["paused"])
        self.assertTrue(done.wait(5))
        writer.join(5)
        self.assertTrue(settings.load_state()["paused"])

    def test_the_lock_file_is_private(self):
        with settings.state_lock():
            pass
        mode = settings.STATE_LOCK_PATH.stat().st_mode & 0o777
        self.assertEqual(mode, settings.PRIVATE_FILE_MODE)


if __name__ == "__main__":
    unittest.main()
