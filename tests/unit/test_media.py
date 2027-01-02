from __future__ import annotations

import array
import errno
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
import zipfile
from pathlib import Path
from typing import List, Tuple
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests/helpers")]

import range_server  # noqa: E402
from pi_mc_launcher.social import calls  # noqa: E402
from pi_mc_launcher.multimedia import media, ytdlp  # noqa: E402
from pi_mc_launcher.core.websocket import BINARY  # noqa: E402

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

    def test_others_cant_reach_into_your_network(self) -> None:
        for bad in ("http://127.0.0.1/", "http://localhost:8080/a", "https://192.168.1.1/", "http://[::1]/", "http://169.254.169.254/x", "http://10.0.0.7/"):
            with self.assertRaises(media.MediaError, msg=bad):
                media.check_public(bad)
        media.check_public("https://1.1.1.1/video.mp4")


class YtDlp(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mine = Path(folder.name) / "tools" / ytdlp.PROGRAM
        patch = mock.patch.object(ytdlp, "default_data_dir", return_value=Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def files(self, data: bytes, sum_of: bytes) -> object:
        sums = f"{'0' * 64}  other\n{hashlib.sha256(sum_of).hexdigest()}  {ytdlp.PROGRAM}\n".encode()
        return mock.patch.object(ytdlp, "_load", side_effect=lambda name, most: sums if "SUMS" in name else data)

    def test_only_what_its_makers_published(self) -> None:
        with self.files(b"evil", b"good"), mock.patch.object(ytdlp.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ytdlp.NoVideo, "yt-dlp"):
                ytdlp.command(lambda text: None)
        self.assertFalse(self.mine.exists())
        with self.files(b"good", b"good"):
            self.assertIn(str(self.mine), ytdlp.command(lambda text: None))
        self.assertEqual(self.mine.read_bytes(), b"good")
        with mock.patch.object(ytdlp, "_load", side_effect=OSError) as load:
            ytdlp.command(lambda text: None)
            load.assert_not_called()  # it is new
            os.utime(self.mine, (1, 1))
            self.assertIn(str(self.mine), ytdlp.command(lambda text: None))  # old, but there is no internet
            load.assert_called()

    def test_a_full_disk(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        with self.files(b"good", b"good"), mock.patch.object(Path, "write_bytes", side_effect=full):
            with mock.patch.object(ytdlp.shutil, "which", return_value=None), self.assertRaisesRegex(ytdlp.NoVideo, "no space left"):
                ytdlp.command(lambda text: None)

    def test_in_the_windows_app(self) -> None:
        old = self.mine.with_name("yt-dlp.exe")
        old.parent.mkdir()
        old.write_bytes(b"x")
        temporary = Path(self.mine.parents[1])
        for name in ("_MEI1/yt_dlp_ejs", "_MEI2/other"):
            (temporary / name).mkdir(parents=True)
        with mock.patch.object(ytdlp, "IS_WINDOWS", True), mock.patch.dict(os.environ, PIMC_BUNDLE="x"), self.files(b"good", b"good"), \
                mock.patch.object(ytdlp.tempfile, "gettempdir", return_value=str(temporary)):  # fmt: skip
            self.assertEqual(ytdlp.command(lambda text: None), [sys.executable, "--yt-dlp"])
        self.assertFalse(old.exists())
        self.assertEqual([p.name for p in temporary.glob("_MEI*")], ["_MEI2"])
        with zipfile.ZipFile(self.mine, "w") as program:
            program.writestr("__main__.py", "import sys; print(sys.argv[1:]); sys.exit(3)")
        env = {**os.environ, "PI_MC_DIR": str(self.mine.parents[1])}
        run = subprocess.run([sys.executable, ROOT / "launcher.py", "--yt-dlp", "-g", "--", "a b"], env=env, capture_output=True, text=True)
        self.assertEqual((run.stdout.strip(), run.returncode), ("['-g', '--', 'a b']", 3), run.stderr)

    def test_find(self) -> None:
        def answer(out: str, err: str = "") -> object:
            return mock.patch.object(ytdlp.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, out, err))

        with mock.patch.object(ytdlp, "command", return_value=["yt-dlp"]):
            with answer("https://a/v\nhttps://a/s\n") as run:
                self.assertEqual(ytdlp.find("https://example.org/--exec", lambda text: None), ["https://a/v", "https://a/s"])
            self.assertEqual(run.call_args[0][0][-2:], ["--", "https://example.org/--exec"])
            with answer("", "ERROR: [youtube] abc: Private video"), self.assertRaisesRegex(ytdlp.NoVideo, "Private video"):
                ytdlp.find("https://example.org/", lambda text: None)

    @unittest.skipIf(sys.platform == "win32", "needs a shell script")
    def test_a_song_by_its_name(self) -> None:
        program = self.mine.parents[1] / "yt-dlp"
        program.write_text('#!/bin/sh\nfor last; do :; done\n[ "$last" = "ytsearch1:Some One A Song" ] && echo https://www.youtube.com/watch?v=x\n')
        program.chmod(0o755)
        with mock.patch.object(ytdlp, "command", return_value=[str(program)]):
            self.assertEqual(ytdlp.search("ytsearch1:Some One\x00  A Song", lambda text: None), "https://www.youtube.com/watch?v=x")
            with self.assertRaisesRegex(ytdlp.NoVideo, "doesn't know"):
                ytdlp.search("ytsearch1:other", lambda text: None)
            with self.assertRaisesRegex(ytdlp.NoVideo, "no name"):
                ytdlp.search("ytsearch1: ", lambda text: None)

    def test_folders_that_windows_does_not_follow(self) -> None:
        real = os.path.realpath

        def realpath(path: str, **more: object) -> str:
            if "Codex" in str(path):
                raise OSError(errno.EINVAL, "The path cannot be traversed because it contains an untrusted mount point")
            return real(path, **more)

        done = subprocess.CompletedProcess([], 0, "https://a/v\n", "")
        path = os.pathsep.join(("/usr/bin", "/opt/Codex/bin", "/bin"))
        with mock.patch.object(ytdlp.os.path, "realpath", side_effect=realpath), mock.patch.dict(os.environ, PATH=path), \
                mock.patch.object(ytdlp, "command", return_value=["python", "yt-dlp"]), \
                mock.patch.object(ytdlp.subprocess, "run", return_value=done) as run:  # fmt: skip
            self.assertEqual(ytdlp.find("https://example.org/", lambda text: None), ["https://a/v"])
        self.assertEqual(run.call_args.kwargs["env"]["PATH"], os.pathsep.join(("/usr/bin", "/bin")))


@needs_gstreamer
class Playing(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.web = range_server.Server(0, folder.name)
        threading.Thread(target=self.web.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def play(self, name: str, start: str = "-1") -> tuple:
        """What the game would get: pictures, seconds of sound, the last word, and how far it was in the end."""
        address = f"http://127.0.0.1:{self.web.server_port}/{name}\n{start}\n"
        run = subprocess.Popen([sys.executable, ROOT / "launcher.py", "--play"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        run.stdin.write(address.encode())
        run.stdin.flush()
        pictures, sound, end, at = [], 0, None, (0, 0)
        while end is None:
            kind, size = struct.unpack(">BI", run.stdout.read(5))
            data = run.stdout.read(size)
            if kind == media.PICTURE:
                pictures.append(data)
            elif kind == media.SOUND:
                sound += size
            elif kind == media.TIME:
                at = struct.unpack(">qq", data)
            elif kind == media.END:
                end = data.decode()
        run.stdin.close()
        run.stdout.close()
        self.assertEqual(run.wait(10), 0)
        return pictures, sound / 4 / 48000, end, at

    def make(self, name: str, video: str, audio: str) -> None:
        line = f"webmmux name=mux ! filesink location={json.dumps(str(self.folder / name))} "
        if video:
            line += f"videotestsrc pattern=red num-buffers={video} ! video/x-raw,width=640,height=360,framerate=30/1 ! vp8enc deadline=1 ! mux. "
        if audio:
            line += f"audiotestsrc num-buffers={audio} samplesperbuffer=1024 ! audio/x-raw,rate=48000 ! audioconvert ! vorbisenc ! mux."
        making = GST.parse_launch(line)
        making.set_state(GST.State.PLAYING)
        making.get_bus().timed_pop_filtered(30 * GST.SECOND, GST.MessageType.EOS | GST.MessageType.ERROR)
        making.set_state(GST.State.NULL)

    def sound(self, path: Path, start: float = 0, seconds: float = 30) -> tuple:
        """What the game gets for an emote."""
        order = f"{path}\n{start}\n{seconds}\n".encode()
        out = subprocess.run([sys.executable, ROOT / "launcher.py", "--emote-sound"], input=order, stdout=subprocess.PIPE, timeout=60).stdout
        got = {}
        while out:
            kind, size = struct.unpack(">BI", out[:5])
            got[kind], out = got.get(kind, b"") + out[5 : 5 + size], out[5 + size :]
        return len(got.get(media.SOUND, b"")) / 2 / media.EMOTE_RATE, got.get(media.END), got.get(media.NOTE, b"").decode()

    def clip(self, path: Path, pictures: list) -> str:
        name = str(path).encode()
        data = struct.pack(">I", len(name)) + name + b"".join(struct.pack(">II", at, len(p)) + p for at, p in pictures)
        return subprocess.run([sys.executable, ROOT / "launcher.py", "--clip"], input=data, capture_output=True, timeout=60).stdout.decode().strip()

    def test_a_clip_from_pictures(self) -> None:
        from gi.repository import GdkPixbuf

        plain = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 854, 480)
        plain.fill(0xFF0000FF)
        red = bytes(plain.save_to_bufferv("jpeg", [], [])[1])
        path = self.folder / "clip ü.webm"
        self.assertEqual(self.clip(path, [(i * 50, red) for i in range(60)]), "done")
        self.assertEqual(path.read_bytes()[:4], b"\x1a\x45\xdf\xa3")
        path.rename(self.folder / "clip.webm")
        pictures, _, end, at = self.play("clip.webm")
        self.assertEqual(end, "")
        self.assertGreater(len(pictures), 20)
        self.assertAlmostEqual(at[1], 3000, delta=150)
        for bad in ([(0, b"no picture")], [(0, red), (50, b"")]):
            self.assertNotEqual(self.clip(path, bad), "done")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["clip.webm"])  # nothing half done

    def test_too_many_pictures_are_dropped(self) -> None:
        for rate, most, left in ((60, 30, 60), (30, 20, 40), (25, 30, 50), (30, 30, 60)):
            line = GST.parse_launch(f"videotestsrc num-buffers={rate * 2} ! video/x-raw,framerate={rate}/1 ! identity name=first ! fakesink name=end")
            seen: list = []
            line.get_by_name("end").get_static_pad("sink").add_probe(GST.PadProbeType.BUFFER, lambda _p, _i: (seen.append(1), GST.PadProbeReturn.OK)[1])
            media.at_most(line.get_by_name("first"), most)
            line.set_state(GST.State.PLAYING)
            line.get_bus().timed_pop_filtered(20 * GST.SECOND, GST.MessageType.EOS | GST.MessageType.ERROR)
            line.set_state(GST.State.NULL)
            self.assertAlmostEqual(len(seen), left, delta=2, msg=f"{rate} to {most}")

    def test_sounds_for_emotes(self) -> None:
        self.make("with a video & #1.webm", 30, 94)  # two seconds of sound
        path = self.folder / "with a video & #1.webm"
        for start, seconds, length, rest in ((0, 30, 2, b""), (0, 0.5, 0.5, b"more"), (1.5, 30, 0.5, b"")):
            got, end, note = self.sound(path, start, seconds)
            self.assertEqual((end, note), (rest, ""))
            self.assertAlmostEqual(got, length, delta=0.06)
        self.assertIn("over before", self.sound(path, 60)[2])
        (self.folder / "text.mp3").write_text("not a sound")
        self.assertIn("no sound", self.sound(self.folder / "text.mp3")[2])
        self.make("silent.webm", 10, 0)
        self.assertIn("no sound", self.sound(self.folder / "silent.webm")[2])
        self.assertIn("no such file", self.sound(self.folder / "gone.mp3")[2])

    def test_start_in_the_middle(self) -> None:
        self.make("long.webm", "240", "375")  # 8 seconds
        pictures, sound, end, at = self.play("long.webm", "4")
        self.assertEqual(end, "")
        self.assertAlmostEqual(at[1], 8000, delta=100)
        self.assertGreater(at[0], 5000)
        self.assertTrue(0.1 < sound < 4.2, sound)  # what is left, less the time to load
        self.assertIn("private network", self.play("long.webm", "5 shared")[2])

    def test_pictures_and_sound_from_two_addresses(self) -> None:
        self.make("v.webm", "90", "")
        self.make("a.webm", "", "141")
        got = {media.PICTURE: 0, media.SOUND: 0}

        def out(kind: int, data: bytes) -> None:
            if kind in got:
                got[kind] += len(data)

        base = f"http://127.0.0.1:{self.web.server_port}/"
        media.Player([base + "v.webm", base + "a.webm"], out).run()
        self.assertGreater(got[media.PICTURE] / (media.WIDTH * media.HEIGHT * 4), 60)
        self.assertAlmostEqual(got[media.SOUND] / 4 / 48000, 3, delta=0.3)

    def test_a_video_with_sound(self) -> None:
        self.make("video.webm", "60", "94")
        start = time.monotonic()
        pictures, sound, end, _at = self.play("video.webm")
        self.assertEqual(end, "")
        self.assertGreater(len(pictures), 40)
        self.assertGreater(time.monotonic() - start, 1.5)  # as fast as it should be watched
        self.assertEqual(len(pictures[0]), media.WIDTH * media.HEIGHT * 4)
        middle = len(pictures[5]) // 2 + media.WIDTH * 2
        red, green, blue, _ = pictures[5][middle : middle + 4]
        self.assertTrue(red > 200 and green < 60 and blue < 60, (red, green, blue))
        self.assertAlmostEqual(sound, 2, delta=0.3)

    def test_what_is_no_video(self) -> None:
        (self.folder / "noise.mp4").write_bytes(b"nothing useful " * 100)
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


@needs_gstreamer
class EmoteSounds(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "song.wav"
        with wave.open(str(self.file), "wb") as out:  # five minutes
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(8000)
            out.writeframes(array.array("h", [9000 if i // 10 % 2 else -9000 for i in range(8000)]).tobytes() * 300)

    def ask(self, start: str, seconds: str) -> Tuple[List[tuple], float]:
        """What the game gets when it asks for a sound."""
        code = "from pi_mc_launcher.multimedia import media; raise SystemExit(media.emote_sound_for_game())"
        env = {**os.environ, "PYTHONPATH": str(Path(media.__file__).parents[2])}
        lines = f"{self.file}\n{start}\n{seconds}\n".encode()
        out = subprocess.run([sys.executable, "-c", code], input=lines, capture_output=True, env=env, timeout=60, check=True).stdout
        packets, at = [], 0
        while at < len(out):
            kind, size = struct.unpack_from(">BI", out, at)
            packets.append((kind, out[at + 5 : at + 5 + size]))
            at += 5 + size
        sound = sum(len(data) for kind, data in packets if kind == media.SOUND)
        return packets, sound / 2 / media.EMOTE_RATE

    def test_all_of_a_long_one(self) -> None:
        packets, seconds = self.ask("0", "0")
        self.assertAlmostEqual(seconds, 300, delta=0.2)
        self.assertEqual(packets[-1], (media.END, b""))
        self.assertGreater(len(packets), 100)  # bit by bit, so nobody has to keep all of it
        self.assertLess(max(len(data) for _, data in packets), 1 << 20)

    def test_a_part(self) -> None:
        packets, seconds = self.ask("100.5", "45")
        self.assertAlmostEqual(seconds, 45, delta=0.001)
        self.assertEqual(packets[-1], (media.END, b"more"))
        packets, seconds = self.ask("290", "45")
        self.assertAlmostEqual(seconds, 10, delta=0.2)
        self.assertEqual(packets[-1], (media.END, b""))
        self.assertEqual(self.ask("400", "0")[0], [(media.NOTE, b"The sound is over before its start")])

if __name__ == "__main__":
    unittest.main()
