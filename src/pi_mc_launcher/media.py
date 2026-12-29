"""Sound and pictures through GStreamer: the player behind the screens in the game, and what a call needs.

`launcher.py --play` is started by Pi Client. It reads an address from its input and writes the decoded pictures and
sound to its output, in packets: one byte for the kind, four for the length, then the data.
"""

from __future__ import annotations

import http.client
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, List, Optional

from . import USER_AGENT
from .bundle import child_env
from .system import NO_WINDOW

PICTURE, SOUND, NOTE, END = 1, 2, 3, 4
WIDTH, HEIGHT = 640, 360  # has to match Video.java
CALL_WIDTH, CALL_HEIGHT = 320, 180
SCHEMES = ("http", "https", "rtsp")
INSTALL = "sudo apt install gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav gir1.2-gstreamer-1.0"
# Parts of a processor or a raw sensor that show up next to real webcams, above all on a Raspberry Pi
NOT_A_WEBCAM = re.compile(r"pisp|hevc|codec|rp1|unicam|bcm2835|\bisp\b", re.I)


class MediaError(Exception):
    """Shown to the player."""


def gst() -> Any:
    """GStreamer, ready for use."""
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
    except (ImportError, ValueError):
        raise MediaError(f"GStreamer is missing. Install it with: {INSTALL}") from None
    if not Gst.is_initialized():
        Gst.init(None)
    return Gst


def certificates() -> Any:
    """The AppImage and the Windows app bring their own list of who to trust, or know where the system has it."""
    file = os.environ.get("SSL_CERT_FILE") if os.environ.get("PIMC_BUNDLE") else None
    if not file:
        return None
    from gi.repository import Gio, GLib

    try:
        return Gio.TlsFileDatabase.new(file)
    except GLib.Error:
        return None


def check() -> List[str]:
    """For the self-test: what of all this doesn't work here."""
    Gst = gst()
    wanted = "playbin souphttpsrc hlsdemux qtdemux matroskademux tsdemux openh264dec vp8dec vp9dec faad mpg123audiodec opusdec vorbisdec"
    wanted += " jpegdec jpegenc aspectratiocrop videorate autoaudiosrc autoaudiosink"
    missing = [name for name in wanted.split() if Gst.ElementFactory.find(name) is None]
    problems = [f"GStreamer has no {' '.join(missing)}"] if missing else []
    download = Gst.parse_launch("souphttpsrc name=web location=https://piston-meta.mojang.com/mc/game/version_manifest_v2.json ! fakesink")
    trust = certificates()
    if trust:
        download.get_by_name("web").set_property("tls-database", trust)
    download.set_state(Gst.State.PLAYING)
    end = download.get_bus().timed_pop_filtered(30 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    download.set_state(Gst.State.NULL)
    if end is None or end.type == Gst.MessageType.ERROR:
        problems.append(f"GStreamer can't download: {end.parse_error() if end else 'too slow'}")
    return problems


def bytes_of(buffer: Any) -> bytes:
    return buffer.extract_dup(0, buffer.get_size())


def check_address(text: str) -> str:
    """A complete web address, or a MediaError."""
    text = text.strip()
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urllib.parse.urlsplit(text)
        good = parts.scheme.lower() in SCHEMES and parts.hostname and not re.search(r"[\s\x00-\x1f]", text)
    except ValueError:
        good = False
    if not good:
        raise MediaError("Enter a web address that starts with https://")
    return text


def is_page(address: str) -> bool:
    """Whether this is a web page and not a video itself."""
    if not address.lower().startswith("http"):
        return False
    try:
        request = urllib.request.Request(address, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=15) as answer:
            return answer.headers.get_content_type() in ("text/html", "application/xhtml+xml")
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            raise MediaError("There is nothing at this address") from None
        return "html" in (exc.headers.get_content_type() or "")
    except (OSError, ValueError, http.client.HTTPException):
        return False  # old radio stations answer in their own way; the player finds out


def video_in_page(address: str) -> str:
    """Pages like YouTube don't say where their video is. yt-dlp knows, if the player installed it."""
    program = shutil.which("yt-dlp")
    if program is None:
        raise MediaError("That is a web page, not a video. With yt-dlp installed, many video sites work")
    wanted = "best[height<=480][acodec!=none][vcodec!=none]/best[acodec!=none][vcodec!=none]/best"
    command = [program, "--ignore-config", "--no-playlist", "--no-warnings", "-f", wanted, "-g", "--", address]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=60, env=child_env(), stdin=subprocess.DEVNULL, **NO_WINDOW
        )
    except (OSError, subprocess.TimeoutExpired):
        raise MediaError("yt-dlp did not answer") from None
    lines = [line for line in done.stdout.splitlines() if line.startswith("http")]
    if not lines:
        reason = next((line for line in reversed(done.stderr.splitlines()) if "ERROR" in line), "")
        raise MediaError(("No video found in that page. " + re.sub(r"^ERROR:\s*(\[[^]]*\]\s*)?", "", reason)).strip()[:200])
    return lines[0]


class Player:
    """Plays one address and hands out pictures (RGBA) and sound (48 kHz stereo, 16 bit)."""

    def __init__(self, address: str, out: Callable[[int, bytes], None]) -> None:
        self.gst = Gst = gst()
        self.out = out
        self.pictures = 0
        self.over = threading.Event()
        self.play = Gst.ElementFactory.make("playbin")
        if self.play is None:
            raise MediaError(f"GStreamer has no player. Install it with: {INSTALL}")
        # Pictures wait as long as the game holds back sound to have some in reserve
        video = Gst.parse_bin_from_description(
            "videorate drop-only=true max-rate=30 ! videoconvert ! videoscale add-borders=true ! "
            f"video/x-raw,format=RGBA,width={WIDTH},height={HEIGHT},pixel-aspect-ratio=1/1 ! "
            "appsink name=sink emit-signals=true max-buffers=2 drop=true ts-offset=100000000",
            True,
        )
        audio = Gst.parse_bin_from_description(
            "audioconvert ! audioresample ! audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved ! "
            "appsink name=sink emit-signals=true max-buffers=50 drop=true",
            True,
        )
        for kind, part in ((PICTURE, video), (SOUND, audio)):
            part.get_by_name("sink").connect("new-sample", self._sample, kind)
        self.play.set_property("video-sink", video)
        self.play.set_property("audio-sink", audio)
        self.play.set_property("flags", 0x1 | 0x2 | 0x200)  # video, sound, and deinterlacing; no subtitles
        self.play.set_property("uri", address)
        self.play.connect("deep-element-added", self._added)

    def _added(self, _play: Any, _part: Any, element: Any) -> None:
        if element.find_property("user-agent"):
            element.set_property("user-agent", USER_AGENT)
        if element.find_property("tls-database"):
            trust = certificates()
            if trust:
                element.set_property("tls-database", trust)

    def _sample(self, sink: Any, kind: int) -> Any:
        sample = sink.emit("pull-sample")
        if sample is not None:
            self.pictures += kind == PICTURE
            self.out(kind, bytes_of(sample.get_buffer()))
        return self.gst.FlowReturn.OK

    def run(self) -> None:
        """Until the end of the video, or stop()."""
        Gst = self.gst
        bus = self.play.get_bus()
        kinds = Gst.MessageType.ERROR | Gst.MessageType.EOS | Gst.MessageType.ELEMENT | Gst.MessageType.BUFFERING
        missing = ""
        live = self.play.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.NO_PREROLL
        try:
            while not self.over.is_set():
                message = bus.timed_pop_filtered(200 * Gst.MSECOND, kinds)
                if message is None:
                    continue
                if message.type == Gst.MessageType.BUFFERING and not live:
                    ready = message.parse_buffering() >= 100
                    self.play.set_state(Gst.State.PLAYING if ready else Gst.State.PAUSED)
                elif message.type == Gst.MessageType.ELEMENT:
                    about = message.get_structure()
                    if about is not None and about.get_name() == "missing-plugin":
                        missing = str(about.get_value("name") or "a decoder")
                        self.out(NOTE, f"This computer can't play a part of it: {missing}".encode())
                elif message.type == Gst.MessageType.EOS:
                    if self.pictures == 1:
                        self.over.wait()  # a single picture stays
                    return
                elif message.type == Gst.MessageType.ERROR:
                    problem, _details = message.parse_error()
                    raise MediaError(f"This computer has no decoder for it: {missing}" if missing else f"Can't play this: {problem.message}")
        finally:
            self.play.set_state(Gst.State.NULL)

    def stop(self) -> None:
        self.over.set()


def play_for_game() -> int:
    """The other side is Video.java. It closes our input when nobody watches any more."""
    if sys.stdin is None or sys.stdout is None:
        return 1
    pipe, lock = sys.stdout.buffer, threading.Lock()
    player: List[Player] = []

    def out(kind: int, data: bytes) -> None:
        with lock:
            try:
                pipe.write(struct.pack(">BI", kind, len(data)) + data)
                pipe.flush()
            except (OSError, ValueError):
                for p in player:
                    p.stop()

    try:
        address = check_address(sys.stdin.buffer.readline(8192).decode(errors="replace"))
        gst()
        if is_page(address):
            address = video_in_page(address)
        player.append(Player(address, out))

        def wait_for_game() -> None:
            while os.read(0, 4096):  # not through sys.stdin, which Python can't close while this waits
                pass
            player[0].stop()

        threading.Thread(target=wait_for_game, daemon=True).start()
        player[0].run()
        out(END, b"")
    except MediaError as exc:
        out(END, str(exc).encode())
    return 0


def player_flags(command: List[str]) -> List[str]:
    """Tells Pi Client how to start the player."""
    parts = [*command, "--play"]
    return [f"-Dpiclient.player={len(parts)}", *(f"-Dpiclient.player.{i}={part}" for i, part in enumerate(parts))]


def webcam_source() -> Optional[Any]:
    """The first webcam of this computer, not opened yet."""
    Gst = gst()
    monitor = Gst.DeviceMonitor.new()
    monitor.add_filter("Video/Source", None)
    monitor.start()
    try:
        for device in monitor.get_devices():
            facts = device.get_properties()
            about = device.get_display_name() + " " + (facts.to_string() if facts else "")
            if not NOT_A_WEBCAM.search(about):
                return device.create_element(None)
    finally:
        monitor.stop()
    return None


class Capture:
    """Runs a small pipeline that ends in an appsink and hands out what arrives there."""

    def __init__(self, source: Any, rest: str, take: Callable[[bytes], None], failed: Callable[[str], None]) -> None:
        """source: an element, or the name of one with its settings."""
        self.gst = Gst = gst()
        self.take, self.failed = take, failed
        self.stopped = False
        try:
            if isinstance(source, str):
                self.pipeline = Gst.parse_launch(f"{source} ! {rest}")
            else:
                self.pipeline = Gst.Pipeline.new(None)
                body = Gst.parse_bin_from_description(rest, True)
                self.pipeline.add(source)
                self.pipeline.add(body)
                if not source.link(body):
                    raise MediaError("The webcam doesn't fit")
        except Exception as exc:  # GLib.Error, when a part is not installed
            raise exc if isinstance(exc, MediaError) else MediaError(f"{exc}. Install what is missing with: {INSTALL}") from None
        self.pipeline.get_by_name("sink").connect("new-sample", self._sample)
        bus = self.pipeline.get_bus()
        self.pipeline.set_state(Gst.State.PLAYING)
        threading.Thread(target=self._watch, args=(bus,), daemon=True).start()

    def _watch(self, bus: Any) -> None:
        Gst = self.gst
        while not self.stopped:
            message = bus.timed_pop_filtered(300 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if message is not None and not self.stopped:
                text = message.parse_error()[0].message if message.type == Gst.MessageType.ERROR else "it stopped"
                self.stop()
                self.failed(text)
                return

    def _sample(self, sink: Any) -> Any:
        sample = sink.emit("pull-sample")
        if sample is not None and not self.stopped:
            self.take(bytes_of(sample.get_buffer()))
        return self.gst.FlowReturn.OK

    def set(self, element: str, name: str, value: Any) -> None:
        self.pipeline.get_by_name(element).set_property(name, value)

    def stop(self) -> None:
        self.stopped = True
        self.pipeline.set_state(self.gst.State.NULL)


def microphone(take: Callable[[bytes], None], failed: Callable[[str], None], source: str = "autoaudiosrc") -> Capture:
    """Hands out 16 kHz mono sound, 16 bit, in pieces of any size."""
    rest = "audioconvert ! audioresample ! audio/x-raw,format=S16LE,rate=16000,channels=1 ! appsink name=sink emit-signals=true sync=false"
    return Capture(source, rest, take, failed)


def webcam(take: Callable[[bytes], None], failed: Callable[[str], None], per_second: int, source: str = "") -> Capture:
    """Hands out JPEG pictures in the size of a call."""
    found: Any = source or webcam_source()
    if found is None:
        raise MediaError("No webcam found")
    rest = (
        f"decodebin ! videoconvert ! videorate drop-only=true max-rate={per_second} ! aspectratiocrop aspect-ratio=16/9 ! videoscale ! "
        f"video/x-raw,format=I420,width={CALL_WIDTH},height={CALL_HEIGHT},pixel-aspect-ratio=1/1 ! jpegenc name=jpeg quality=60 ! "
        "appsink name=sink emit-signals=true sync=false max-buffers=1 drop=true"
    )
    return Capture(found, rest, take, failed)


class Speaker:
    """Plays the sound of one person. A short reserve covers gaps in the network."""

    RESERVE = 0.12  # seconds
    MOST = 0.5  # more than this would lag behind

    def __init__(self, rate: int, sink: str = "autoaudiosink sync=false") -> None:
        self.gst = Gst = gst()
        self.rate = rate
        try:
            self.pipeline = Gst.parse_launch(
                f"appsrc name=in format=time is-live=true do-timestamp=true caps=audio/x-raw,format=S16LE,rate={rate},channels=1,layout=interleaved ! "
                f"audioconvert ! audioresample ! {sink}"
            )
        except Exception as exc:
            raise MediaError(f"{exc}") from None
        self.source = self.pipeline.get_by_name("in")
        self.waiting: List[bytes] = []
        self.until = 0.0  # when everything given to the speakers is over
        self.pipeline.set_state(Gst.State.PLAYING)

    def play(self, samples: bytes, now: float) -> None:
        """now: a clock that never goes back."""
        if self.until < now:
            self.waiting.append(samples)
            if sum(map(len, self.waiting)) < self.RESERVE * self.rate * 2:
                return
            samples, self.waiting, self.until = b"".join(self.waiting), [], now
        elif self.until - now > self.MOST:
            return
        self.until += len(samples) / 2 / self.rate
        self.source.emit("push-buffer", self.gst.Buffer.new_wrapped(samples))

    def stop(self) -> None:
        self.pipeline.set_state(self.gst.State.NULL)


def jpeg_size(data: bytes) -> tuple[int, int]:
    """Width and height, without unpacking a picture from someone else. (0, 0) if it is not a JPEG."""
    at = 2 if data[:2] == b"\xff\xd8" else len(data)
    while at + 9 < len(data) and data[at] == 0xFF:
        kind = data[at + 1]
        if kind in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack_from(">HH", data, at + 5)
            return width, height
        at += 2 + struct.unpack_from(">H", data, at + 2)[0]
    return 0, 0


LAUNCHER = Path(__file__).resolve().parents[2] / "launcher.py"
