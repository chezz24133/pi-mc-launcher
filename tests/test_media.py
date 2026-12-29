from __future__ import annotations

import array
import functools
import http.server
import json
import math
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pi_mc_launcher import calls, media  # noqa: E402
from pi_mc_launcher.websocket import BINARY  # noqa: E402

try:
    GST = media.gst()
    HAVE = all(GST.ElementFactory.find(n) for n in ("playbin", "vp8enc", "webmmux", "vorbisenc", "jpegenc", "aspectratiocrop"))
except media.MediaError:
    HAVE = False
needs_gstreamer = unittest.skipUnless(HAVE, "needs GStreamer with its good plugins")


def wait(check, seconds: float = 15) -> bool:
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.02)
    return bool(check())


class Sounds(unittest.TestCase):
    def test_a_tone_survives_packing(self) -> None:
        tone = array.array("h", [int(9000 * math.sin(i / 7)) for i in range(6400)])
        coder, back = calls.Encoder(), array.array("h")
        for at in range(0, len(tone), 640):
            packet = coder.encode(tone[at : at + 640])
            self.assertEqual(len(packet), calls.HEAD + 320)
            back.frombytes(calls.decode(packet))
        off = calls.loudness(array.array("h", [a - b for a, b in zip(tone[640:], back[640:])]))
        self.assertLess(off, 400)
        self.assertEqual(len(calls.decode(b"\xff\xff\xff" + b"\x77" * 9)), 36)  # nonsense does no harm

    def test_jpeg_size(self) -> None:
        good = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08" + struct.pack(">HH", 180, 320) + b"more"
        self.assertEqual(media.jpeg_size(good), (320, 180))
        for bad in (b"", b"\xff\xd8", b"PNG...........", good[:9], b"\xff\xd8\xff\xe0\x00\x00" * 4):
            self.assertEqual(media.jpeg_size(bad), (0, 0))


class Addresses(unittest.TestCase):
    def test_check(self) -> None:
        self.assertEqual(media.check_address(" example.org/a.mp4 "), "https://example.org/a.mp4")
        for bad in ("", "file:///etc/passwd", "ftp://a/b", "https://", "http://a b/"):
            with self.assertRaises(media.MediaError, msg=bad):
                media.check_address(bad)

    def test_pages_need_yt_dlp(self) -> None:
        with mock.patch.object(media.shutil, "which", return_value=None), self.assertRaisesRegex(media.MediaError, "yt-dlp"):
            media.video_in_page("https://example.org/watch")
        done = subprocess.CompletedProcess([], 0, "https://cdn.example.org/v.mp4\n", "")
        with mock.patch.object(media.shutil, "which", return_value="/usr/bin/yt-dlp"), mock.patch.object(
            media.subprocess, "run", return_value=done
        ) as run:
            self.assertEqual(media.video_in_page("https://example.org/--exec"), "https://cdn.example.org/v.mp4")
        self.assertEqual(run.call_args[0][0][-2:], ["--", "https://example.org/--exec"])


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


@needs_gstreamer
class Playing(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=folder.name))
        self.web.handle_error = lambda *args: None  # the player stops reading when it knows enough
        threading.Thread(target=self.web.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def play(self, name: str) -> tuple:
        """What the game would get: pictures, seconds of sound, and the last word."""
        address = f"http://127.0.0.1:{self.web.server_port}/{name}\n"
        run = subprocess.Popen([sys.executable, ROOT / "launcher.py", "--play"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        run.stdin.write(address.encode())
        run.stdin.flush()
        pictures, sound, end = [], 0, None
        while end is None:
            kind, size = struct.unpack(">BI", run.stdout.read(5))
            data = run.stdout.read(size)
            if kind == media.PICTURE:
                pictures.append(data)
            elif kind == media.SOUND:
                sound += size
            elif kind == media.END:
                end = data.decode()
        run.stdin.close()
        run.stdout.close()
        self.assertEqual(run.wait(10), 0)
        return pictures, sound / 4 / 48000, end

    def test_a_video_with_sound(self) -> None:
        line = (
            "webmmux name=mux ! filesink location={} "
            "videotestsrc pattern=red num-buffers=60 ! video/x-raw,width=640,height=360,framerate=30/1 ! vp8enc deadline=1 ! mux. "
            "audiotestsrc num-buffers=94 samplesperbuffer=1024 ! audio/x-raw,rate=48000 ! audioconvert ! vorbisenc ! mux."
        ).format(json.dumps(str(self.folder / "video.webm")))
        making = media.gst().parse_launch(line)
        making.set_state(GST.State.PLAYING)
        making.get_bus().timed_pop_filtered(30 * GST.SECOND, GST.MessageType.EOS | GST.MessageType.ERROR)
        making.set_state(GST.State.NULL)
        start = time.monotonic()
        pictures, sound, end = self.play("video.webm")
        self.assertEqual(end, "")
        self.assertGreater(len(pictures), 40)
        self.assertGreater(time.monotonic() - start, 1.5)  # as fast as it should be watched
        self.assertEqual(len(pictures[0]), media.WIDTH * media.HEIGHT * 4)
        middle = len(pictures[5]) // 2 + media.WIDTH * 2
        red, green, blue, _ = pictures[5][middle : middle + 4]
        self.assertTrue(red > 200 and green < 60 and blue < 60, (red, green, blue))
        self.assertAlmostEqual(sound, 2, delta=0.3)

    def test_what_is_no_video(self) -> None:
        (self.folder / "page.html").write_text("<html>hello</html>")
        (self.folder / "noise.mp4").write_bytes(b"nothing useful " * 100)
        with mock.patch.dict("os.environ", {"PATH": ""}):
            self.assertIn("web page", self.play("page.html")[2])
        self.assertIn("Can't play", self.play("noise.mp4")[2])
        self.assertIn("nothing at this address", self.play("missing.mp4")[2])


@needs_gstreamer
class Line(unittest.TestCase):
    def test_voice_and_webcam_go_out_and_come_back(self) -> None:
        sent, pictures, voices, problems = [], [], [], []

        class Socket:
            def __init__(self, *args) -> None:
                self.back, self.shut = [], threading.Event()

            def send(self, kind: int, data: bytes) -> None:
                if self.shut.is_set():
                    raise OSError
                sent.append(data)
                if kind == BINARY:
                    self.back.append(bytes.fromhex("ab" * 16) + data)

            def receive(self, seconds: float):
                while not self.back:
                    if self.shut.wait(0.01):
                        raise OSError
                return BINARY, self.back.pop(0)

            def close(self) -> None:
                self.shut.set()

        with mock.patch.object(calls, "WebSocketClient", Socket):
            line = calls.Line(
                "ws://x", "ticket", lambda who, jpeg: pictures.append((who, jpeg)), voices.append, lambda *p: problems.append(p),
                ("audiotestsrc is-live=true", "videotestsrc is-live=true", "fakesink"),
            )  # fmt: skip
            line.microphone(True)
            line.webcam(True)
            self.assertTrue(wait(lambda: sum(w != "" for w, _ in pictures) > 20 and voices.count("ab" * 16) > 20), problems)
            line.webcam(False)
            time.sleep(0.3)
            before = len(pictures)
            time.sleep(0.3)
            self.assertEqual(len(pictures), before)  # the webcam is really off
            line.close()
        self.assertEqual(sent[0], b"ticket")
        self.assertEqual(problems, [])
        self.assertEqual({media.jpeg_size(jpeg) for _, jpeg in pictures}, {(320, 180)})
        self.assertLess(max(len(jpeg) for _, jpeg in pictures[-5:]), 25_000)


if __name__ == "__main__":
    unittest.main()
