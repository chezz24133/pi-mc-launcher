"""The camera of Pi Client as a webcam for other apps, on Linux.

Pi Client (Broadcast.java) runs `launcher.py --webcam` and writes the pictures to it. They go to a webcam made by the kernel module
v4l2loopback, which every app can use, or else to PipeWire, which needs no setup but which fewer apps know. OBS for Windows and Mac has
a virtual camera of its own, so there this is not needed.
"""

from __future__ import annotations

import errno
import os
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, List, Tuple

from ..core.bundle import child_env
from .media import OUR_WEBCAM, MediaError, bytes_of, gst

DEVICES = Path("/sys/devices/virtual/video4linux")
MOST = (1920, 1920, 60)  # wide, high, pictures a second
PKEXEC = "/usr/bin/pkexec"
APT = "/usr/bin/apt-get"
# Runs as root, after the desktop asked for the password. The headers are what the module is built with, for this kernel and later ones
SETUP = f"""set -e
export DEBIAN_FRONTEND=noninteractive PATH=/usr/sbin:/usr/bin:/sbin:/bin
kernel=$(uname -r)
apt-get -o DPkg::Lock::Timeout=120 update || true
wanted="v4l2loopback-dkms linux-headers-$kernel"
case "$kernel" in
    *rpi-2712) later=linux-headers-rpi-2712 ;;
    *rpi-v8) later=linux-headers-rpi-v8 ;;
    *) later="linux-headers-${{kernel##*-}}" ;;
esac
if apt-cache show "$later" >/dev/null 2>&1; then wanted="$wanted $later"; fi
apt-get -y -o DPkg::Lock::Timeout=120 install $wanted
if ! grep -rqs "^options v4l2loopback" /etc/modprobe.d; then
    echo 'options v4l2loopback video_nr=42 card_label="{OUR_WEBCAM}" exclusive_caps=1' > /etc/modprobe.d/pimc-webcam.conf
fi
echo v4l2loopback > /etc/modules-load.d/pimc-webcam.conf
modprobe v4l2loopback
udevadm settle || true
"""


def loopback() -> str:
    """The webcam that we can write to, ours if there are several, or ''."""
    found: List[Tuple[bool, str]] = []
    for folder in DEVICES.glob("video*"):
        try:
            name = (folder / "name").read_text().strip()
        except OSError:
            continue
        device = f"/dev/{folder.name}"
        if os.access(device, os.W_OK):
            found.append((name != OUR_WEBCAM, device))
    return min(found)[1] if found else ""


def can_set_up() -> bool:
    return os.access(PKEXEC, os.X_OK) and os.access(APT, os.X_OK)


def about(ready: bool) -> str:
    if ready:
        return "Ready. In the game press N, then Stream, then As a webcam"
    if can_set_up():
        return "Lets Discord, browsers and other apps use it. Installs v4l2loopback and asks for your password"
    return "Install the package v4l2loopback of your system, so that Discord, browsers and other apps can use it"


def set_up() -> str:
    """Returns what went wrong, or ''."""
    try:
        done = subprocess.run([PKEXEC, "/bin/sh", "-c", SETUP], env=child_env(), capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    except OSError as exc:
        return f"Could not start: {exc}"
    if done.returncode in (126, 127) and "apt" not in done.stdout.lower():
        return "Cancelled"
    if done.returncode:
        lines = [line for line in (done.stderr + done.stdout).splitlines() if line.startswith(("E:", "modprobe:", "Error"))]
        return f"That didn't work. {lines[0] if lines else done.stderr.strip()[-200:]}"[:300]
    if not loopback():
        return "Installed. Restart the computer once, so that the webcam appears"
    return ""


def pipeline(wide: int, high: int, rate: int, device: str) -> str:
    begin = (
        f"appsrc name=in format=time is-live=true do-timestamp=true max-buffers=2 leaky-type=downstream "
        f"caps=video/x-raw,format=BGRx,width={wide},height={high},framerate={rate}/1 ! videoconvert ! "
        f"video/x-raw,format=YUY2,width={wide},height={high},framerate={rate}/1 ! "
    )
    if device:
        return f"{begin}appsink name=out sync=false max-buffers=1 drop=true"  # Loopback writes them
    sink = gst().ElementFactory.make("pipewiresink", None)
    if sink is None:
        raise MediaError("PipeWire can't be used here")
    # With its own pool, nothing comes any more after 16 pictures. Older versions don't have the choice
    pool = "use-bufferpool=false " if sink.find_property("use-bufferpool") else ""
    return (
        f'{begin}queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 leaky=downstream ! '
        f'pipewiresink mode=provide sync=false {pool}stream-properties="props,media.class=Video/Source,media.role=Camera,'
        f'node.name=pimc-camera,node.description=\\"{OUR_WEBCAM}\\""'
    )


class Loopback:
    """Writes to v4l2loopback like to a file. GStreamer's v4l2sink shares two pictures with the apps instead, and ends with
    "Internal data stream error" as soon as a slow app holds both."""

    S_FMT, S_PARM = 0xC0D05605, 0xC0CC5616  # VIDIOC_..., with structs of 208 and 204 bytes
    OUTPUT, NO_FIELD, SRGB = 2, 1, 8

    def __init__(self, device: str, wide: int, high: int, rate: int) -> None:
        import fcntl

        self.file = -1
        try:
            self.file = os.open(device, os.O_RDWR)
            size = wide * high * 2
            form = struct.pack(
                "=IIII4sIIII", self.OUTPUT, 0, wide, high, b"YUYV", self.NO_FIELD, wide * 2, size, self.SRGB
            )
            got = fcntl.ioctl(self.file, self.S_FMT, form.ljust(208, b"\0"))
            if struct.unpack_from("=II4s", got, 8) != (wide, high, b"YUYV"):
                raise MediaError("Another app still uses the webcam in another size. Close it there first")
            fcntl.ioctl(self.file, self.S_PARM, struct.pack("=IIIII", self.OUTPUT, 0, 0, 1, rate).ljust(204, b"\0"))
        except OSError as exc:
            self.close()
            busy = exc.errno == errno.EBUSY
            raise MediaError("Another program sends to the webcam" if busy else f"The webcam can't be used: {exc.strerror}") from None
        except MediaError:
            self.close()
            raise

    def write(self, picture: bytes) -> None:
        os.write(self.file, picture)

    def close(self) -> None:
        if self.file >= 0:
            os.close(self.file)
        self.file = -1


class Webcam:
    """Shows the last picture again and again: apps think a webcam is broken when nothing comes."""

    def __init__(self, wide: int, high: int, rate: int, device: str) -> None:
        self.gst = Gst = gst()
        self.rate = rate
        self.stopped = threading.Event()
        self.problem = ""
        self.picture = Gst.Buffer.new_wrapped(bytes(wide * high * 4))
        self.loopback = Loopback(device, wide, high, rate) if device else None
        self.written = b"\x10\x80" * (wide * high)  # black
        try:
            self.pipeline: Any = Gst.parse_launch(pipeline(wide, high, rate, device))
        except MediaError:
            raise
        except Exception as exc:  # GLib.Error, when a part is not installed
            if self.loopback:
                self.loopback.close()
            raise MediaError(str(exc)) from None
        self.source = self.pipeline.get_by_name("in")
        self.out = self.pipeline.get_by_name("out")
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            message = self.pipeline.get_bus().timed_pop_filtered(Gst.SECOND, Gst.MessageType.ERROR)
            self.pipeline.set_state(Gst.State.NULL)
            if self.loopback:
                self.loopback.close()
            raise MediaError(message.parse_error()[0].message if message else "The webcam can't be used")
        self.thread = threading.Thread(target=self._repeat, daemon=True)
        self.thread.start()

    def show(self, data: bytes) -> None:
        self.picture = self.gst.Buffer.new_wrapped(data)

    def _send(self, last: Any) -> Any:
        """Returns the picture that went out."""
        picture = self.picture
        if self.loopback is None:
            self.source.emit("push-buffer", picture.copy())  # the pixels are not copied
            return picture
        if picture is not last:  # the same one doesn't have to be converted again
            self.source.emit("push-buffer", picture)
        sample = self.out.emit("try-pull-sample", 0)
        if sample:
            self.written = bytes_of(sample.get_buffer())
        self.loopback.write(self.written)
        return picture

    def _repeat(self) -> None:
        bus = self.pipeline.get_bus()
        due = time.monotonic()
        last = None
        while not self.stopped.is_set():
            try:
                last = self._send(last)
            except OSError as exc:
                self.problem = f"The webcam stopped: {exc.strerror}"
            message = bus.pop_filtered(self.gst.MessageType.ERROR)
            if message is not None:
                self.problem = message.parse_error()[0].message
            if self.problem:
                self.stopped.set()
            due = max(due + 1 / self.rate, time.monotonic() - 0.1)
            self.stopped.wait(max(0.0, due - time.monotonic()))

    def stop(self) -> None:
        self.stopped.set()
        self.thread.join(3)
        self.pipeline.set_state(self.gst.State.NULL)
        if self.loopback:
            self.loopback.close()


def _say(word: str, text: str) -> None:
    print(word, " ".join(text.split()), flush=True)


def _exactly(size: int) -> bytes:
    parts = []
    while size:
        data = os.read(0, min(size, 1 << 20))
        if not data:
            return b""
        parts.append(data)
        size -= len(data)
    return b"".join(parts)


def for_game() -> int:
    """The other side is Broadcast.java: one line with the size, then pictures. It closes our input at the end."""
    line = b""
    while not line.endswith(b"\n") and len(line) < 100:
        data = os.read(0, 1)
        if not data:
            return 1
        line += data
    wide, high, rate = (int(part) for part in line.split())
    if not (0 < wide <= MOST[0] and 0 < high <= MOST[1] and 0 < rate <= MOST[2]) or wide % 2 or high % 2:
        _say("failed", "That size doesn't work")
        return 1
    device = loopback()
    try:
        camera = Webcam(wide, high, rate, device)
    except MediaError as exc:
        _say("failed", str(exc) if device else "Press Set Up in the launcher's settings, under Game Camera as a Webcam")
        return 1
    _say("on", f'Apps see "{OUR_WEBCAM}"' if device else "Only for apps with PipeWire. For all, use Set Up in the launcher's settings")
    while not camera.stopped.is_set():
        picture = _exactly(wide * high * 4)
        if not picture:
            break
        camera.show(picture)
    camera.stop()
    if camera.problem:
        _say("failed", camera.problem)
    return 0

