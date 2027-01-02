"""A call from the launcher: your voice and webcam, and what the others send. The game has the same in Call.java."""

from __future__ import annotations

import array
import math
import queue
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import USER_AGENT
from ..multimedia import media
from . import secret
from ..core.websocket import BINARY, TEXT, WebSocketClient

VOICE, PICTURE, VIDEO_SOUND = 1, 2, 3  # the first byte of a packet, as in friends_server.py
RATE = {VOICE: 16_000, VIDEO_SOUND: 24_000}
ID = 16  # bytes in front of what others send
PACKET = 640  # samples of the microphone, 40 ms
LOUD, HOLD = 260, 12  # quieter is noise; packets that still go out after the last loud one
LONGEST = 1200  # bytes in a packet of sound
BIGGEST = 60_000  # bytes in a picture
PER_SECOND = 20
GOOD_SIZE = 9_000  # bytes for a picture
QUIET_SECONDS = 90

HEAD = 3
STEPS = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143,
    157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707,
    1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]  # fmt: skip


def _moves() -> List[List[Tuple[int, int]]]:
    """For each step and code: how the value changes, and the next step."""
    table = []
    for index, step in enumerate(STEPS):
        row = []
        for code in range(16):
            change = (step >> 3) + (step if code & 4 else 0) + (step >> 1 if code & 2 else 0) + (step >> 2 if code & 1 else 0)
            later = min(88, max(0, index + (-1, -1, -1, -1, 2, 4, 6, 8)[code & 7]))
            row.append((-change if code & 8 else change, later))
        table.append(row)
    return table


MOVES = _moves()


class Encoder:
    """IMA ADPCM, the same as Adpcm.java."""

    def __init__(self) -> None:
        self.value = self.index = 0

    def encode(self, samples: "array.array[int]") -> bytes:
        value, index = self.value, self.index
        out = bytearray((value >> 8 & 255, value & 255, index))
        first = 0
        for i, sample in enumerate(samples):
            step, gap, code = STEPS[index], sample - value, 0
            if gap < 0:
                code, gap = 8, -gap
            if gap >= step:
                code |= 4
                gap -= step
            if gap >= step >> 1:
                code |= 2
                gap -= step >> 1
            if gap >= step >> 2:
                code |= 1
            change, index = MOVES[index][code]
            value = max(-32768, min(32767, value + change))
            if i & 1:
                out.append(first | code)
            else:
                first = code << 4
        self.value, self.index = value, index
        return bytes(out)


def decode(data: bytes) -> bytes:
    """16-bit samples, lowest byte first."""
    value = int.from_bytes(data[:2], "big", signed=True)
    index = min(88, max(0, int.from_bytes(data[2:3], "big", signed=True)))  # it comes from someone else
    out = array.array("h")
    for pair in data[HEAD:]:
        for code in (pair >> 4, pair & 15):
            change, index = MOVES[index][code]
            value = max(-32768, min(32767, value + change))
            out.append(value)
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def loudness(samples: "array.array[int]") -> float:
    return math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))


class Line:
    """One call, from picking up to hanging up. The callbacks run on its threads."""

    def __init__(
        self,
        url: str,
        ticket: str,
        on_picture: Callable[[str, bytes], None],
        on_voice: Callable[[str], None],
        on_problem: Callable[[str, str], None],
        sources: Tuple[str, str, str] = ("autoaudiosrc", "", "autoaudiosink sync=false"),
        keys: Optional[secret.CallKeys] = None,
    ) -> None:
        """on_picture and on_voice get who it is from, "" for yourself. on_problem gets "mic", "webcam", "sound" or "call",
        and a text. sources: microphone, webcam and speakers; tests use others. keys: encrypt what goes out and comes in."""
        self._url, self._ticket = url, ticket
        self._on_picture, self._on_voice, self._on_problem = on_picture, on_voice, on_problem
        self._sources, self._keys = sources, keys
        self._out: "queue.Queue[bytes]" = queue.Queue(50)
        self._over = threading.Event()
        self._lock = threading.Lock()
        self._captures: Dict[str, media.Capture] = {}
        self._speakers: Dict[Tuple[str, int], media.Speaker] = {}
        self._samples = bytearray()
        self._encoder = Encoder()
        self._hold = 0
        self._quality = 60
        self._silent = False
        self.switching = threading.Lock()  # for who turns the microphone and webcam on and off
        threading.Thread(target=self._talk, name="call", daemon=True).start()

    def close(self) -> None:
        self._over.set()
        self.microphone(False)
        self.webcam(False)

    # What you send

    def microphone(self, on: bool) -> None:
        self._switch("mic", on, lambda failed: media.microphone(self._heard, failed, self._sources[0]))

    def webcam(self, on: bool) -> None:
        self._switch("webcam", on, lambda failed: media.webcam(self._filmed, failed, PER_SECOND, self._sources[1]))

    def _switch(self, what: str, on: bool, start: Callable[[Callable[[str], None]], media.Capture]) -> None:
        """Opening a device can take a moment, so this must not run on the thread of the window."""
        with self._lock:
            old = self._captures.pop(what, None)
            if old:
                old.stop()
            if on and not self._over.is_set():
                try:
                    self._captures[what] = start(lambda text: self._on_problem(what, text))
                except media.MediaError as exc:
                    self._on_problem(what, str(exc))

    def _heard(self, data: bytes) -> None:
        self._samples += data
        while len(self._samples) >= PACKET * 2:
            samples = array.array("h", bytes(self._samples[: PACKET * 2]))
            del self._samples[: PACKET * 2]
            if sys.byteorder == "big":
                samples.byteswap()
            self._hold = HOLD if loudness(samples) > LOUD else self._hold - 1
            if self._hold > 0:
                self._send(VOICE, self._encoder.encode(samples))
                self._on_voice("")

    def _filmed(self, jpeg: bytes) -> None:
        change = -5 if len(jpeg) > GOOD_SIZE else 2 if len(jpeg) < GOOD_SIZE * 0.7 else 0
        quality = max(20, min(85, self._quality + change))
        camera = self._captures.get("webcam")
        if quality != self._quality and camera:
            self._quality = quality
            camera.set("jpeg", "quality", quality)
        if self._out.qsize() < 8:  # late pictures are worthless
            self._send(PICTURE, jpeg)
        self._on_picture("", jpeg)

    def _send(self, kind: int, data: bytes) -> None:
        try:
            self._out.put_nowait(bytes([kind]) + data)
        except queue.Full:
            pass

    # What arrives

    def _talk(self) -> None:
        socket = None
        try:
            socket = WebSocketClient(self._url + "/media", USER_AGENT)
            socket.send(TEXT, self._ticket.encode())
            threading.Thread(target=self._sender, args=(socket,), name="call sender", daemon=True).start()
            while not self._over.is_set():
                kind, data = socket.receive(QUIET_SECONDS)
                if kind == BINARY and len(data) > ID + 1:
                    who, kind, data = data[:ID].hex(), data[ID], data[ID + 1 :]
                    found = self._keys.unlock(who, kind, data) if self._keys else (kind, data)
                    if found:
                        self._take(who, *found)
        except OSError:
            if not self._over.is_set():
                self._on_problem("call", "The call was cut off")
        finally:
            self.close()
            if socket:
                socket.close()
            for speaker in self._speakers.values():
                speaker.stop()

    def _sender(self, socket: WebSocketClient) -> None:
        try:
            while not self._over.is_set():
                try:
                    packet = self._out.get(timeout=0.2)
                except queue.Empty:
                    continue
                locked = self._keys.lock(packet[0], packet[1:]) if self._keys else packet
                if locked:
                    socket.send(BINARY, locked)
        except OSError:
            pass
        finally:
            socket.close()  # the receiver stops too

    def _take(self, who: str, kind: int, data: bytes) -> None:
        if kind in RATE and HEAD < len(data) <= LONGEST:
            if kind == VOICE:
                self._on_voice(who)
            if self._silent:
                return
            try:
                speaker = self._speakers.get((who, kind))
                if speaker is None:
                    speaker = self._speakers[who, kind] = media.Speaker(RATE[kind], self._sources[2])
                speaker.play(decode(data), time.monotonic())
            except media.MediaError as exc:
                self._silent = True
                self._on_problem("sound", str(exc))
        elif kind == PICTURE and len(data) <= BIGGEST and media.jpeg_size(data) == (media.CALL_WIDTH, media.CALL_HEIGHT):
            self._on_picture(who, data)


def safety(message: Dict[str, Any]) -> str:
    """Whether others could listen, for the title of a call."""
    state, names = message.get("safe", "off"), ", ".join(message.get("missing", []))
    return {
        "wait": "",
        "on": " • encrypted" + (f", {names} can't hear you" if names else ""),
        "blocked": f" • nothing is sent: {names} lost the encryption",
    }.get(state, " • not encrypted")


def describe(member: Dict[str, Any], me: str) -> str:
    """One line about someone in the call."""
    shows = {"webcam": "webcam", "game": "their game", "world": "a camera in their world", "video": "a video"}.get(member.get("shows", ""), "")
    if member["id"] == me and shows:
        shows = "your " + shows if shows == "webcam" else shows
    return " • ".join(filter(None, ("Shows " + shows if shows else "Voice", "" if member.get("mic") else "Muted")))
