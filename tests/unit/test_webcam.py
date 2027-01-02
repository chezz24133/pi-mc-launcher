"""The camera of the game as a webcam, and the sound of a call."""

from __future__ import annotations

import array
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from pi_mc_launcher.multimedia import media, webcam  # noqa: E402

try:
    media.gst()
    HAS_GST = True
except media.MediaError:
    HAS_GST = False


@unittest.skipUnless(sys.platform == "linux", "Linux only")
class WebcamTest(unittest.TestCase):
    def test_which_device(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(webcam, "DEVICES", Path(tmp)):
            self.assertEqual(webcam.loopback(), "")
            for number, name in ((3, "OBS Virtual Camera"), (42, media.OUR_WEBCAM)):
                (Path(tmp) / f"video{number}").mkdir()
                (Path(tmp) / f"video{number}/name").write_text(name + "\n")
                with mock.patch.object(webcam.os, "access", return_value=True):
                    self.assertEqual(webcam.loopback(), f"/dev/video{number}")
            with mock.patch.object(webcam.os, "access", return_value=False):
                self.assertEqual(webcam.loopback(), "")  # nobody may write to those

    def test_setting_it_up(self) -> None:
        subprocess.run(["/bin/sh", "-n", "-c", webcam.SETUP], check=True)
        self.assertIn(f'card_label="{media.OUR_WEBCAM}"', webcam.SETUP)
        for code, out, err, says in ((126, "", "", "Cancelled"), (100, "", "E: Unable to locate package x", "Unable to locate"), (0, "", "", "Restart")):
            done = subprocess.CompletedProcess([], code, out, err)
            with mock.patch.object(webcam.subprocess, "run", return_value=done), mock.patch.object(webcam, "loopback", return_value=""):
                self.assertIn(says, webcam.set_up())

    def helper(self, sent: bytes) -> str:
        done = subprocess.run([sys.executable, ROOT / "launcher.py", "--webcam"], input=sent, capture_output=True, timeout=30)
        return done.stdout.decode()

    def test_sizes_that_make_no_sense(self) -> None:
        for size in (b"0 0 30\n", b"99999 720 30\n", b"641 360 30\n", b"640 360 900\n"):
            self.assertIn("failed", self.helper(size))

    @unittest.skipUnless(HAS_GST, "needs GStreamer")
    def test_pictures_arrive_and_the_last_one_stays(self) -> None:
        with mock.patch.object(webcam, "Loopback") as device:
            camera = webcam.Webcam(64, 36, 30, "/dev/video42")
            self.addCleanup(camera.stop)
            time.sleep(0.2)
            camera.show(b"\xff\xff\xff\x00" * (64 * 36))
            time.sleep(0.8)
        sent = [call.args[0] for call in device.return_value.write.call_args_list]
        self.assertTrue(20 <= len(sent) <= 40, len(sent))
        self.assertEqual({len(picture) for picture in sent}, {64 * 36 * 2})
        self.assertLess(sent[0][0], 30)  # black before the first one
        self.assertTrue(all(picture[0] > 220 for picture in sent[-12:]))  # white, again and again although it came only once
        self.assertFalse(camera.problem)

    @unittest.skipUnless(HAS_GST, "needs GStreamer")
    def test_says_why_it_stopped(self) -> None:
        with mock.patch.object(webcam, "Loopback") as device:
            device.return_value.write.side_effect = OSError(19, "No such device")
            camera = webcam.Webcam(64, 36, 30, "/dev/video42")
            self.addCleanup(camera.stop)
            self.assertTrue(camera.stopped.wait(3))
        self.assertIn("No such device", camera.problem)

    @unittest.skipUnless(HAS_GST and webcam.loopback(), "needs v4l2loopback")
    def test_slow_apps_do_not_stop_it(self) -> None:
        """They hold the pictures for long. That ended GStreamer's own v4l2sink after a few seconds."""
        Gst, device = media.gst(), webcam.loopback()
        try:
            camera = webcam.Webcam(640, 360, 30, device)
        except media.MediaError as exc:
            self.skipTest(str(exc))
        self.addCleanup(camera.stop)
        for _ in range(8):
            app = Gst.parse_launch(f"v4l2src device={device} ! identity sleep-time=400000 ! fakesink sync=false")
            app.set_state(Gst.State.PLAYING)
            time.sleep(2)
            app.set_state(Gst.State.NULL)
            self.assertFalse(camera.stopped.is_set(), camera.problem)


class RingtoneTest(unittest.TestCase):
    def test_soft_and_short(self) -> None:
        samples = array.array("h", media.ringtone(16_000))
        self.assertEqual(len(samples), 16_000)
        self.assertTrue(3000 < max(map(abs, samples)) < 12_000)
        self.assertLess(max(map(abs, samples[-20:])), 60)  # no click at the end

    def test_rings_until_nobody_calls(self) -> None:
        try:
            import gi

            gi.require_version("Adw", "1")
            from pi_mc_launcher.ui.call_panel import CallPanel
        except (ImportError, ValueError):
            self.skipTest("needs GTK")
        panel = mock.Mock(callers={"a": 1}, ringer=None, bell=7)
        with mock.patch.object(media, "Speaker") as speaker:
            self.assertTrue(CallPanel._beep(panel))
            self.assertTrue(CallPanel._beep(panel))
        speaker.assert_called_once()
        self.assertEqual(speaker.return_value.play.call_count, 2)
        panel.callers = {}
        self.assertFalse(CallPanel._beep(panel))
        time.sleep(0.1)
        speaker.return_value.stop.assert_called_once()
        self.assertEqual((panel.bell, panel.ringer), (0, None))
        with mock.patch.object(media, "Speaker", side_effect=media.MediaError("none")):
            panel.callers = {"a": 1}
            self.assertTrue(CallPanel._beep(panel))

    def test_never_the_error_sound_of_windows(self) -> None:
        for file in (ROOT / "src/pi_mc_launcher").rglob("*.py"):
            text = file.read_text(encoding="utf-8")
            for word in (".beep(", "MessageBeep", "error_bell("):
                self.assertNotIn(word, text, file.name)


if __name__ == "__main__":
    unittest.main()
