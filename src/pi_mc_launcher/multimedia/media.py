"""Sound and pictures through GStreamer: the player behind the screens in the game, and what a call needs.

`launcher.py --play` is started by Pi Client. Its input is an address, then a line with the second to start at and maybe the
word "shared", then lines like "seek 12.5". It writes the decoded pictures and sound to its output, in packets: one byte for
the kind, four for the length, then the data.
"""

from __future__ import annotations

import array
import collections
import http.client
import ipaddress
import math
import os
import re
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Deque, Iterable, Iterator, List, Optional, Tuple

from .. import USER_AGENT
from . import ytdlp

PICTURE, SOUND, NOTE, END, TIME, ADDRESS = 1, 2, 3, 4, 5, 6
AHEAD = 0.6  # seconds that sound is ahead of the pictures. The game keeps that much in reserve, see Voice.java
WIDTH, HEIGHT = 640, 360  # has to match Video.java
CALL_WIDTH, CALL_HEIGHT = 320, 180
SCHEMES = ("http", "https", "rtsp")
INSTALL = "sudo apt install gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav gir1.2-gstreamer-1.0"
# Parts of a processor or a raw sensor that show up next to real webcams, above all on a Raspberry Pi
OUR_WEBCAM = "Pi Client Camera"  # see webcam.py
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


def at_most(element: Any, per_second: int) -> None:
    """Drops pictures in front of this element that are too many. GStreamer's own videorate crashes in version 1.26 when a video
    has no fixed number of pictures a second, as those from a webcam or the clips of Pi Client."""
    Gst = gst()
    pause = Gst.SECOND // per_second
    due = 0

    def look(_pad: Any, info: Any) -> Any:
        nonlocal due
        at = info.get_buffer().pts
        if at == Gst.CLOCK_TIME_NONE:
            return Gst.PadProbeReturn.OK
        if due - 2 * pause < at < due - pause // 10:  # earlier ones come after a jump back
            return Gst.PadProbeReturn.DROP
        due = due + pause if at < due + pause else at + pause
        return Gst.PadProbeReturn.OK

    element.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, look)


def check() -> List[str]:
    """For the self-test: what of all this doesn't work here."""
    Gst = gst()
    wanted = "playbin souphttpsrc hlsdemux qtdemux matroskademux tsdemux openh264dec vp8dec vp9dec faad mpg123audiodec opusdec vorbisdec"
    wanted += " jpegdec jpegenc aspectratiocrop autoaudiosrc autoaudiosink"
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


def check_public(address: str) -> None:
    """An address from another player must not reach into the network at home."""
    if os.environ.get("PIMC_TEST_LOCAL"):
        return
    parts = urllib.parse.urlsplit(address)
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, ValueError):
        raise MediaError("There is no such web address") from None
    if not all(ipaddress.ip_address(f[4][0].split("%")[0]).is_global for f in found):
        raise MediaError("That address is inside a private network, so it is not opened for others")


class _Careful(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def is_page(address: str, shared: bool = False) -> bool:
    """Whether this is a web page and not a video itself."""
    if not address.lower().startswith("http"):
        return False
    opener = urllib.request.build_opener(*([_Careful] if shared else []))
    try:
        with opener.open(urllib.request.Request(address, headers={"User-Agent": USER_AGENT}), timeout=15) as answer:
            return answer.headers.get_content_type() in ("text/html", "application/xhtml+xml")
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            raise MediaError("There is nothing at this address") from None
        return "html" in (exc.headers.get_content_type() or "")
    except (OSError, ValueError, http.client.HTTPException):
        return False  # old radio stations answer in their own way; the player finds out


class Player:
    """Plays one address and hands out pictures (RGBA), sound (48 kHz stereo, 16 bit) and how far it is."""

    def __init__(self, addresses: List[str], out: Callable[[int, bytes], None], start: Callable[[], float] = lambda: 0.0) -> None:
        """addresses: one, or one for pictures and one for sound. start: asked for the second to begin at once that is possible."""
        self.gst = Gst = gst()
        self.out, self.start = out, start
        self.pictures = 0
        self.over = threading.Event()
        self.wishes: Deque[float] = collections.deque(maxlen=1)  # seconds to jump to
        video = self._part(
            "videoconvert name=first ! videoscale add-borders=true ! "
            f"video/x-raw,format=RGBA,width={WIDTH},height={HEIGHT},pixel-aspect-ratio=1/1 ! "
            f"appsink name=sink emit-signals=true max-buffers=2 drop=true ts-offset={int((AHEAD + 0.05) * Gst.SECOND)}",
            PICTURE,
        )
        audio = self._part(
            "audioconvert ! audioresample ! audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved ! "
            "appsink name=sink emit-signals=true max-buffers=50",
            SOUND,
        )
        if len(addresses) == 1:
            self.play = self._make("playbin")
            self.play.set_property("video-sink", video)
            self.play.set_property("audio-sink", audio)
            self.play.set_property("flags", 0x1 | 0x2 | 0x200)  # video, sound, and deinterlacing; no subtitles
            self.play.set_property("uri", addresses[0])
            self.play.connect("deep-element-added", self._added)
        else:
            self.play = Gst.Pipeline.new(None)
            self.play.connect("deep-element-added", self._added)
            for address, part, kind in zip(addresses, (video, audio), ("video/", "audio/")):
                source, wait = self._make("uridecodebin"), self._make("queue")
                wait.set_property("max-size-time", 3 * Gst.SECOND)
                wait.set_property("max-size-bytes", 64 << 20)
                wait.set_property("max-size-buffers", 0)
                source.set_property("uri", address)
                for element in (source, wait, part):
                    self.play.add(element)
                wait.link(part)
                source.connect("pad-added", self._linked, wait.get_static_pad("sink"), kind)

    def _make(self, name: str) -> Any:
        element = self.gst.ElementFactory.make(name)
        if element is None:
            raise MediaError(f"GStreamer has no {name}. Install it with: {INSTALL}")
        return element

    def _part(self, description: str, kind: int) -> Any:
        part = self.gst.parse_bin_from_description(description, True)
        part.get_by_name("sink").connect("new-sample", self._sample, kind)
        if kind == PICTURE:
            at_most(part.get_by_name("first"), 30)
        return part

    @staticmethod
    def _linked(_source: Any, pad: Any, to: Any, kind: str) -> None:
        caps = pad.get_current_caps() or pad.query_caps(None)
        if not to.is_linked() and caps.to_string().startswith(kind):
            pad.link(to)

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

    def seek(self, second: float) -> None:
        self.wishes.append(second)

    def _length(self) -> float:
        """In seconds, or 0 for what has no beginning and end: live streams and radio."""
        Gst = self.gst
        question = Gst.Query.new_seeking(Gst.Format.TIME)
        if not self.play.query(question) or not question.parse_seeking()[1]:
            return 0
        known, length = self.play.query_duration(Gst.Format.TIME)
        return length / Gst.SECOND if known and length > 0 else 0

    def _jump(self, second: float) -> None:
        Gst = self.gst
        length = self._length()
        if length:
            self.play.seek_simple(
                Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, int(max(0, min(second, length - 0.5)) * Gst.SECOND)
            )

    def _tell_time(self) -> None:
        length = self._length()
        known, at = self.play.query_position(self.gst.Format.TIME)
        if known:
            self.out(TIME, struct.pack(">qq", at // self.gst.MSECOND, int(length * 1000)))

    def run(self) -> None:
        """Until the end of the video, or stop()."""
        Gst = self.gst
        bus = self.play.get_bus()
        kinds = Gst.MessageType.ERROR | Gst.MessageType.EOS | Gst.MessageType.ELEMENT | Gst.MessageType.BUFFERING | Gst.MessageType.ASYNC_DONE
        missing = ""
        full = True  # enough is loaded
        begun = live = self.play.set_state(Gst.State.PAUSED) == Gst.StateChangeReturn.NO_PREROLL
        if live:
            self.play.set_state(Gst.State.PLAYING)
        told = 0.0
        try:
            while not self.over.is_set():
                message = bus.timed_pop_filtered(100 * Gst.MSECOND, kinds)
                if begun and self.wishes:
                    self._jump(self.wishes.pop())
                if begun and full and time.monotonic() - told > 0.5:
                    told = time.monotonic()
                    self._tell_time()
                if message is None:
                    continue
                if message.type == Gst.MessageType.ASYNC_DONE:
                    if not begun:
                        begun = True
                        second = self.start()
                        if second > 0.5:
                            self._jump(second)
                        if full:
                            self.play.set_state(Gst.State.PLAYING)
                elif message.type == Gst.MessageType.BUFFERING and not live:
                    ready = message.parse_buffering() >= 100
                    if ready != full:
                        full = ready
                        if begun:
                            self.play.set_state(Gst.State.PLAYING if full else Gst.State.PAUSED)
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


class Outbox:
    """Writes to the game in a thread of its own. Sound goes first, and a picture that comes too late is left out."""

    MOST = 400  # pieces of sound, if the game doesn't read at all

    def __init__(self, pipe: Any, lost: Callable[[], None]) -> None:
        self.pipe, self.lost = pipe, lost
        self.first: Deque[Tuple[int, bytes]] = collections.deque(maxlen=self.MOST)
        self.picture: Optional[bytes] = None
        self.closing = False
        self.news = threading.Condition()
        self.thread = threading.Thread(target=self._write, daemon=True)
        self.thread.start()

    def put(self, kind: int, data: bytes) -> None:
        with self.news:
            if kind == PICTURE:
                self.picture = data
            else:
                self.first.append((kind, data))
            self.news.notify()

    def _write(self) -> None:
        try:
            while True:
                with self.news:
                    while not self.first and self.picture is None:
                        if self.closing:
                            return
                        self.news.wait()
                    if self.first:
                        kind, data = self.first.popleft()
                    else:
                        kind, data, self.picture = PICTURE, self.picture or b"", None
                self.pipe.write(struct.pack(">BI", kind, len(data)))
                self.pipe.write(data)
                self.pipe.flush()
        except (OSError, ValueError):
            self.lost()

    def close(self) -> None:
        with self.news:
            self.closing = True
            self.news.notify()
        self.thread.join(5)


def play_for_game() -> int:
    """The other side is Video.java. It closes our input when nobody watches any more."""
    if sys.stdin is None or sys.stdout is None:
        return 1
    player: List[Player] = []
    out = Outbox(sys.stdout.buffer, lambda: [p.stop() for p in player] and None)

    def note(text: str) -> None:
        out.put(NOTE, text.encode())

    lines = _lines()
    try:
        asked = time.monotonic()
        address = next(lines, "")
        second, _, shared = next(lines, "0").partition(" ")
        if address.startswith(ytdlp.SEARCH) and not shared:
            address = ytdlp.search(address, note)
            out.put(ADDRESS, address.encode())
        address = check_address(address)
        if shared:
            check_public(address)
        gst()
        addresses = ytdlp.find(address, note) if is_page(address, bool(shared)) else [address]
        begin = _number(second)
        # Loading takes time, and the others watch on meanwhile
        player.append(Player(addresses, out.put, lambda: begin + time.monotonic() - asked if begin >= 0 else 0.0))

        def listen() -> None:
            for line in lines:
                word, _, value = line.partition(" ")
                if word == "seek":
                    player[0].seek(max(0.0, _number(value)))
            player[0].stop()

        threading.Thread(target=listen, daemon=True).start()
        player[0].run()
        out.put(END, b"")
    except (MediaError, ytdlp.NoVideo) as exc:
        out.put(END, str(exc).encode())
    out.close()
    return 0


EMOTE_RATE = 32_000  # has to match PiEmote.java


def sound_of_file(path: Path, take: Callable[[bytes], Any], start: float = 0, seconds: float = 0) -> bool:
    """Hands out the sound of any file with sound in it, also of a video, bit by bit: one side, 16 bits. seconds: 0 for all of it.
    Returns whether the file goes on after that."""
    Gst = gst()
    if not path.is_file():
        raise MediaError("There is no such file")
    first = int(EMOTE_RATE * max(0.0, start)) * 2
    most = int(EMOTE_RATE * max(0.1, seconds)) * 2 if seconds > 0 else None
    try:
        line = Gst.parse_launch(
            "uridecodebin name=file caps=audio/x-raw expose-all-streams=false ! audioconvert ! audioresample ! "
            f"audio/x-raw,format=S16LE,rate={EMOTE_RATE},channels=1 ! appsink name=sink sync=false max-buffers=50"
        )
    except Exception as exc:  # GLib.Error, when a part is not installed
        raise MediaError(f"{exc}. Install what is missing with: {INSTALL}") from None
    line.get_by_name("file").set_property("uri", path.resolve().as_uri())
    sink, bus = line.get_by_name("sink"), line.get_bus()
    line.set_state(Gst.State.PLAYING)
    given = passed = 0
    news = time.monotonic()
    try:
        while most is None or passed <= first + most:
            sample = sink.emit("try-pull-sample", 200 * Gst.MSECOND)
            if sample is not None:
                data = bytes_of(sample.get_buffer())
                data, passed = data[max(0, first - passed) :], passed + len(data)
                if most is not None:
                    data = data[: most - given]
                if data:
                    take(data)
                    given += len(data)
                news = time.monotonic()
                continue
            problem = bus.pop_filtered(Gst.MessageType.ERROR)
            if problem is not None:
                raise MediaError("There is no sound in this file that this computer can play")
            if sink.get_property("eos"):
                break
            if time.monotonic() > news + 30:
                raise MediaError("Reading this file takes too long")
    finally:
        line.set_state(Gst.State.NULL)
    if not given:
        raise MediaError("The sound is over before its start" if passed else "There is no sound in this file")
    return most is not None and passed > first + most


def emote_sound_for_game() -> int:
    """The other side is Added.java. Its input: the file, where to start, and how many seconds."""
    if sys.stdin is None or sys.stdout is None:
        return 1
    lines = _lines()
    path, start, seconds = (next(lines, "") for _ in range(3))
    out = sys.stdout.buffer
    waiting = bytearray()

    def put(kind: int, data: bytes) -> None:
        out.write(struct.pack(">BI", kind, len(data)) + data)
        out.flush()

    def take(data: bytes) -> None:
        waiting.extend(data)
        if len(waiting) >= EMOTE_RATE * 2:  # a second of it
            put(SOUND, bytes(waiting))
            waiting.clear()

    try:
        more = sound_of_file(Path(path), take, max(0.0, _number(start)), _number(seconds))
        put(SOUND, bytes(waiting))
        put(END, b"more" if more else b"")
    except BrokenPipeError:  # the game doesn't need it any more
        return 0
    except (MediaError, OSError, ValueError) as exc:
        put(NOTE, str(exc).encode())
    return 0


def _number(text: str) -> float:
    """Below 0: from the beginning, whenever that is."""
    try:
        return min(float(text), 1e6)
    except ValueError:
        return -1


def _lines() -> Any:
    """What the game says, until it closes our input. Not through sys.stdin, which Python can't close while a thread waits."""
    rest = b""
    while True:
        data = os.read(0, 4096)
        if not data:
            return
        *whole, rest = (rest + data).split(b"\n")
        for line in whole:
            yield line.decode(errors="replace")


CLIP_BITS = 1_800_000  # a second: half a minute stays below what the friends server takes
CLIP_LONGEST = 4 << 20  # bytes of one picture


def clip_for_game() -> int:
    """The other side is Clips.java. It sends where to save, then pictures, each with its time in milliseconds."""
    if sys.stdin is None or sys.stdout is None:
        return 1
    source = sys.stdin.buffer

    def number() -> Optional[int]:
        data = source.read(4)
        return struct.unpack(">I", data)[0] if len(data) == 4 else None

    def pictures() -> Iterator[Tuple[int, bytes]]:
        while True:
            at, size = number(), number()
            if at is None or size is None:
                return
            data = source.read(size) if size <= CLIP_LONGEST else b""
            if len(data) != size or not data.startswith(b"\xff\xd8"):
                raise MediaError("The pictures of the clip did not arrive")
            yield at, data

    try:
        size = number() or 0
        make_clip(Path(source.read(min(size, 4096)).decode()), pictures())
        answer = "done"
    except (MediaError, OSError, ValueError) as exc:
        answer = str(exc).splitlines()[0] if str(exc) else "The clip could not be made"
    sys.stdout.write(answer + "\n")
    sys.stdout.flush()
    return 0


def make_clip(path: Path, pictures: Iterable[Tuple[int, bytes]]) -> None:
    """A WebM video, which every browser plays. Nothing is left behind if it goes wrong."""
    Gst = gst()
    part = path.with_name(path.name + ".part")
    line = Gst.parse_launch(
        "appsrc name=in format=time block=true max-bytes=4000000 caps=image/jpeg ! jpegdec ! videoconvert ! "
        f"vp8enc deadline=1 cpu-used=6 threads=3 end-usage=vbr target-bitrate={CLIP_BITS} keyframe-max-dist=60 ! webmmux ! filesink name=out"
    )
    line.get_by_name("out").set_property("location", str(part))
    entry, bus = line.get_by_name("in"), line.get_bus()
    try:
        line.set_state(Gst.State.PLAYING)
        for at, data in pictures:
            piece = Gst.Buffer.new_wrapped(data)
            piece.pts = at * Gst.MSECOND
            if entry.emit("push-buffer", piece) != Gst.FlowReturn.OK:
                break
        entry.emit("end-of-stream")
        last = bus.timed_pop_filtered(120 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        if last is None or last.type == Gst.MessageType.ERROR:
            raise MediaError("The clip could not be made" + (f": {last.parse_error()[0].message}" if last else ""))
        line.set_state(Gst.State.NULL)
        part.replace(path)
    finally:
        line.set_state(Gst.State.NULL)
        part.unlink(missing_ok=True)


def player_flags(command: List[str]) -> List[str]:
    """Tells Pi Client how to start the player."""
    parts = [*command, "--play"]
    flags = [f"-Dpiclient.player={len(parts)}", *(f"-Dpiclient.player.{i}={part}" for i, part in enumerate(parts))]
    for name in ("music", "emote-sound", "clip", "webcam") if sys.platform == "linux" else ("music", "emote-sound", "clip"):
        parts[-1] = f"--{name}"
        flags += [f"-Dpiclient.{name}={len(parts)}", *(f"-Dpiclient.{name}.{i}={part}" for i, part in enumerate(parts))]
    return flags


def webcam_source() -> Optional[Any]:
    """The first webcam of this computer, not opened yet."""
    Gst = gst()
    monitor = Gst.DeviceMonitor.new()
    monitor.add_filter("Video/Source", None)
    monitor.start()
    ours = None
    try:
        for device in monitor.get_devices():
            facts = device.get_properties()
            about = device.get_display_name() + " " + (facts.to_string() if facts else "")
            if OUR_WEBCAM in about:
                ours = device  # the camera in the game, if there is no real one
            elif not NOT_A_WEBCAM.search(about):
                return device.create_element(None)
    finally:
        monitor.stop()
    return ours.create_element(None) if ours else None


class Capture:
    """Runs a small pipeline that ends in an appsink and hands out what arrives there."""

    def __init__(self, source: Any, rest: str, take: Callable[[bytes], None], failed: Callable[[str], None], per_second: int = 0) -> None:
        """source: an element, or the name of one with its settings. per_second: at most so many pictures."""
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
        if per_second:
            at_most(self.pipeline.get_by_name("first"), per_second)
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
        f"decodebin ! videoconvert name=first ! aspectratiocrop aspect-ratio=16/9 ! videoscale ! "
        f"video/x-raw,format=I420,width={CALL_WIDTH},height={CALL_HEIGHT},pixel-aspect-ratio=1/1 ! jpegenc name=jpeg quality=60 ! "
        "appsink name=sink emit-signals=true sync=false max-buffers=1 drop=true"
    )
    return Capture(found, rest, take, failed, per_second)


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


class Track:
    """Plays pieces of sound one after the other, from any place in it, once or again and again."""

    def __init__(self, piece: Callable[[int], bytes], pieces: int, rate: int, first: int = 0, again: bool = False, volume: float = 1.0, sink: str = "autoaudiosink") -> None:
        """piece: gives one of them by its number, as 16 bit samples. It is asked on another thread."""
        self.gst = Gst = gst()
        self.piece, self.pieces, self.rate, self.again = piece, pieces, rate, again
        self.following = first
        self.played = 0  # samples
        try:
            self.pipeline = Gst.parse_launch(
                f"appsrc name=in format=time caps=audio/x-raw,format=S16LE,rate={rate},channels=1,layout=interleaved ! "
                f"audioconvert ! audioresample ! volume name=volume ! {sink}"
            )
        except Exception as exc:
            raise MediaError(f"{exc}") from None
        self.pipeline.get_by_name("volume").set_property("volume", volume)
        source = self.pipeline.get_by_name("in")
        source.set_property("max-bytes", rate // 2)
        source.connect("need-data", self._more)
        self.pipeline.set_state(Gst.State.PLAYING)

    def _more(self, source: Any, _size: int) -> None:
        if self.following >= self.pieces and self.again:
            self.following = 0
        try:
            data = self.piece(self.following) if self.following < self.pieces else b""
        except OSError:
            data = b""
        if not data:
            source.emit("end-of-stream")
            return
        self.following += 1
        buffer = self.gst.Buffer.new_wrapped(data)
        count = len(data) // 2
        buffer.pts = self.played * self.gst.SECOND // self.rate
        buffer.duration = count * self.gst.SECOND // self.rate
        self.played += count
        source.emit("push-buffer", buffer)

    def stop(self) -> None:
        self.pipeline.set_state(self.gst.State.NULL)


def ringtone(rate: int = 48_000) -> bytes:
    """Two soft notes, one second. Ours, because the sound that Windows has for apps means that something went wrong."""
    samples = array.array("h", bytes(rate * 2))
    for begin, pitch in ((0.0, 659.26), (0.18, 880.0)):
        first = int(begin * rate)
        for i in range(rate - first):
            at = i / rate
            loud = min(1, at / 0.01) * math.exp(-at * 6) * min(1, (rate - first - i) / (rate * 0.02))
            samples[first + i] += int(5200 * loud * (math.sin(2 * math.pi * pitch * at) + 0.25 * math.sin(4 * math.pi * pitch * at)))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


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


LAUNCHER = Path(__file__).resolve().parents[3] / "launcher.py"
