"""The call on the Friends page: who is in it, their pictures, and your microphone and webcam."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from gi.repository import Adw, Gdk, GLib, Gtk

from ..social import calls
from ..multimedia import media

if TYPE_CHECKING:
    from .friends_page import FriendsPage

RING_EVERY = 2  # seconds
RING_RATE = 48_000


class CallPanel(Gtk.Box):
    """Everything here runs on the window's thread; calls.Line brings its news through GLib.idle_add."""

    def __init__(self, page: "FriendsPage") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.page = page
        self.line: Optional[calls.Line] = None
        self.members: List[Dict[str, Any]] = []
        self.ringing: List[Dict[str, Any]] = []
        self.callers: Dict[str, Adw.AlertDialog] = {}
        self.pictures: Dict[str, bytes] = {}  # the newest one of each player, until the window drew it
        self.drawing = False
        self.spoke: Dict[str, float] = {}
        self.tiles: Dict[str, Dict[str, Any]] = {}
        self.filling = False
        self.bell = 0
        self.ringer: Optional[media.Speaker] = None

        top = Gtk.Box(spacing=6)
        self.title = Gtk.Label(xalign=0, hexpand=True, label="Call")
        self.title.add_css_class("heading")
        top.append(self.title)
        self.mic = Gtk.ToggleButton(icon_name="audio-input-microphone-symbolic", tooltip_text="Microphone. Off closes it")
        self.camera = Gtk.ToggleButton(icon_name="camera-web-symbolic", tooltip_text="Webcam. The others see you while it is on")
        for button in (self.mic, self.camera):
            button.connect("toggled", lambda _b: None if self.filling else self._switched())
            top.append(button)
        hang_up = Gtk.Button(label="Hang Up")
        hang_up.add_css_class("destructive-action")
        hang_up.connect("clicked", lambda _b: self.hang_up())
        top.append(hang_up)
        self.append(top)
        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2, min_children_per_line=1, homogeneous=True)
        self.append(Gtk.ScrolledWindow(child=self.grid, propagate_natural_height=True, max_content_height=380, hscrollbar_policy=Gtk.PolicyType.NEVER))

    # What the server says

    def on_message(self, message: Dict[str, Any]) -> None:
        kind = message.get("t")
        if kind == "ring":
            self._ring(message["from"], message["name"])
        elif kind == "ringless":
            self._stop_ringing(message["from"])
        elif kind == "media":
            self._begin(message["ticket"])
        elif kind == "call":
            self._show(message)

    def over(self) -> None:
        """Also when the connection is lost: the server ended the call then."""
        line, self.line = self.line, None
        if line:
            threading.Thread(target=line.close, daemon=True).start()
        for who in list(self.callers):
            self._stop_ringing(who)
        self.members, self.ringing = [], []
        self.pictures.clear()
        self.tiles.clear()
        self.grid.remove_all()
        self.set_visible(False)

    def hang_up(self) -> None:
        self.page.do("hangup")
        self.over()

    def call(self, who: str) -> None:
        self.page.do("call", id=who)

    def busy(self, who: str) -> bool:
        return any(p["id"] == who for p in [*self.members, *self.ringing])

    # Someone calls you

    def _ring(self, who: str, name: str) -> None:
        self._stop_ringing(who)
        win = self.page.win
        dlg = Adw.AlertDialog(heading=f"{name} Is Calling", body="They hear you as soon as you answer. They see you only if you turn on your webcam.")
        dlg.add_response("no", "Decline")
        dlg.add_response("yes", "Answer")
        dlg.set_response_appearance("yes", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("yes")
        dlg.set_close_response("no")

        def _on_response(_d: Adw.AlertDialog, response: str) -> None:
            if self.callers.pop(who, None) is dlg:
                self._quiet(who)
                self.page.do("answer" if response == "yes" else "reject", id=who)
                if response == "yes":
                    win.stack.set_visible_child(self.page)

        dlg.connect("response", _on_response)
        self.callers[who] = dlg
        dlg.present(win)

        def _click(button: str) -> None:
            if button != "default" and self.callers.get(who) is dlg:
                _on_response(dlg, button)
                dlg.force_close()

        # The dialog is all the launcher itself needs to show
        win.tell("calls", f"call-{who}", f"{name} is calling", "", _click, (("yes", "Answer"), ("no", "Decline")), urgent=True, toast=False)
        if not self.bell:
            self._beep()
            self.bell = GLib.timeout_add_seconds(RING_EVERY, self._beep)

    def _beep(self) -> bool:
        """Never the beep of the system: on Windows that is the sound for errors."""
        if not self.callers:
            self.bell = 0
            ringer, self.ringer = self.ringer, None
            if ringer:
                threading.Thread(target=ringer.stop, daemon=True).start()
            return False
        try:
            if self.ringer is None:
                self.ringer = media.Speaker(RING_RATE)
            self.ringer.play(media.ringtone(RING_RATE), time.monotonic())
        except media.MediaError:
            pass  # the notification and the dialog are still there
        return True

    def _quiet(self, who: str) -> None:
        self.page.win.notifier.withdraw(f"call-{who}")

    def _stop_ringing(self, who: str) -> None:
        dlg = self.callers.pop(who, None)
        if dlg:
            self._quiet(who)
            dlg.force_close()

    # The call

    def _begin(self, ticket: str) -> None:
        old = self.line
        if old:
            threading.Thread(target=old.close, daemon=True).start()

        def _later(show: Any) -> Any:
            # `line` is this call: an older one has nothing to say any more
            return lambda *args: GLib.idle_add(lambda: (show(*args) if self.line is line else None, False)[1])

        def _picture(who: str, jpeg: bytes) -> None:
            if self.line is line:
                self.pictures[who or self.page.me] = jpeg  # a newer one replaces one that was not drawn yet
                if not self.drawing:
                    self.drawing = True
                    GLib.idle_add(self._draw)

        def _voice(who: str) -> None:
            self.spoke[who or self.page.me] = time.monotonic()

        line = self.line = calls.Line(self.page.win.cfg.friends_server, ticket, _picture, _voice, _later(self._problem), keys=self.page.client.call_keys if self.page.client else None)
        self.filling = True
        self.mic.set_active(True)
        self.camera.set_active(False)
        self.filling = False
        self._switched()
        GLib.timeout_add(200, self._light, line)

    def _switched(self) -> None:
        line = self.line
        if line is None:
            return
        mic, camera = self.mic.get_active(), self.camera.get_active()
        self.page.do("show", what="webcam" if camera else "", mic=mic)

        def _work() -> None:  # opening a webcam can take seconds
            with line.switching:
                if (self.mic.get_active(), self.camera.get_active()) == (mic, camera):
                    line.microphone(mic)
                    line.webcam(camera)

        threading.Thread(target=_work, daemon=True).start()

    def _problem(self, what: str, text: str) -> None:
        if what == "call":
            line = self.line  # unless the server just ended the call, and says so in a moment
            GLib.timeout_add(1500, lambda: (self._cut_off(text) if self.line is line else None, False)[1])
            return
        self.page.notice({"mic": "Microphone: ", "webcam": "Webcam: ", "sound": "Speakers: "}.get(what, "") + text)
        button = {"mic": self.mic, "webcam": self.camera}.get(what)
        if button:
            button.set_active(False)

    def _cut_off(self, text: str) -> None:
        self.hang_up()
        self.page.notice(text)

    def _show(self, message: Dict[str, Any]) -> None:
        self.members, self.ringing = message.get("members", []), message.get("ringing", [])
        if not self.members:
            if self.line:
                self.page.notice("The call is over")
            line, self.line = self.line, None
            if line:
                threading.Thread(target=line.close, daemon=True).start()
        self.set_visible(bool(self.members))
        self.title.set_text(("Party voice chat" if message.get("party") else "Call") + f" • {len(self.members)}" + (f" • ringing {', '.join(p['name'] for p in self.ringing)}" if self.ringing else "") + calls.safety(message))
        known = {m["id"] for m in self.members}
        for who in [w for w in self.tiles if w not in known]:
            self.grid.remove(self.tiles.pop(who)["child"])
        for m in self.members:
            tile = self.tiles.get(m["id"]) or self._tile(m["id"])
            tile["name"].set_text("You" if m["id"] == self.page.me else m["name"])
            tile["about"].set_text(calls.describe(m, self.page.me))
            tile["picture"].set_visible(bool(m["shows"]))
            if not m["shows"]:
                tile["picture"].set_paintable(None)
        self.page.call_changed()

    def _tile(self, who: str) -> Dict[str, Any]:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("card")
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True, visible=False)
        picture.set_size_request(160, 90)
        box.append(picture)
        name = Gtk.Label(xalign=0, margin_start=8, margin_top=4)
        name.add_css_class("heading")
        about = Gtk.Label(xalign=0, margin_start=8, margin_bottom=6, wrap=True)
        about.add_css_class("caption")
        box.append(name)
        box.append(about)
        child = Gtk.FlowBoxChild(child=box, focusable=False)
        self.grid.append(child)
        tile = self.tiles[who] = {"child": child, "picture": picture, "name": name, "about": about}
        return tile

    def _draw(self) -> bool:
        self.drawing = False
        shows = {m["id"] for m in self.members if m["shows"]}
        while self.pictures:
            who, jpeg = self.pictures.popitem()
            tile = self.tiles.get(who)
            if tile and who in shows and self.get_mapped():
                try:
                    tile["picture"].set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(jpeg)))
                except GLib.Error:
                    pass  # a broken picture; the next one follows
        return False

    def _light(self, line: calls.Line) -> bool:
        """Green names for who speaks."""
        now = time.monotonic()
        for who, tile in self.tiles.items():
            (tile["name"].add_css_class if now - self.spoke.get(who, 0) < 0.4 else tile["name"].remove_css_class)("success")
        return self.line is line
