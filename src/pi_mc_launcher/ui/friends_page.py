"""The Friends page of the GTK launcher."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from ..social import discord_status, friends
from ..content import world_mods
from ..core.accounts import ensure_fresh_account
from .call_panel import CallPanel
from ..core.config import Profile, save_config, unique_profile_id
from ..game.pi_client import unavailable_reason

if TYPE_CHECKING:
    from .gui_gtk import PiMcLauncherWindow

PARTY = "party"
STATUS = {"hosting": "Hosting a world", "game": "In the game", "launcher": "In the launcher", "offline": "Offline"}
LONGEST_CHAT = 500


def _hears(person: Dict[str, Any]) -> str:
    """What someone in the party listens to, if they share it."""
    song = person.get("song") or {}
    return f" • ♪ {song['title']}" + (f", {song['artist']}" if song.get("artist") else "") if song.get("title") else ""


class FriendsPage(Gtk.Stack):
    def __init__(self, win: "PiMcLauncherWindow") -> None:
        super().__init__()
        self.win = win
        self.client: Optional[friends.FriendsClient] = None
        self.account = ""  # the player the client signed in as
        self.state: Dict[str, Any] = {}
        self.news = friends.News(tell_waiting=win.starts_hidden)
        self.me = ""
        self.site = ""  # of the friends server, for clips
        self.chats: Dict[str, List[str]] = {}
        self.unread: set[str] = set()
        self.chat_ids: List[str] = []
        self.filling = False
        self.toast: Optional[Adw.Toast] = None
        self.question: Optional[Tuple[str, Callable[[List[Dict[str, Any]]], None]]] = None  # about the mods of whose world
        self.tab: Optional[Adw.ViewStackPage] = None
        self.add_named(self._build_intro(), "off")
        self.add_named(self._build_main(), "on")
        self.refresh()

    # Building

    def _build_intro(self) -> Gtk.Widget:
        host = self.win.cfg.friends_server.split("//")[-1]
        page = Adw.StatusPage(
            icon_name="system-users-symbolic",
            title="Play With Friends",
            description=(
                "See who is online, chat, make a party and join each other's single-player worlds.\n\n"
                f"This connects you to {GLib.markup_escape_text(host)}. It checks your Minecraft name with Mojang and stores "
                "your friends. It never gets your login. Friends can see when you play. While you play, it learns who is on the same "
                "server, so that Pi Client players there see each other and their emotes. Calls pass through it, and it never keeps sound or pictures. Afterwards you can link Discord here to use the website too."
            ),
        )
        button = Gtk.Button(label="Turn On Friends", halign=Gtk.Align.CENTER)
        button.add_css_class("suggested-action")
        button.add_css_class("pill")
        button.connect("clicked", lambda _b: self._switch(True))
        page.set_child(button)
        return page

    def _build_main(self) -> Gtk.Widget:
        paned = Gtk.Paned(wide_handle=True, shrink_start_child=False, shrink_end_child=False, position=430)
        left = self._column()
        top = Gtk.Box(spacing=6)
        self.status = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.status.add_css_class("heading")
        top.append(self.status)
        off = Gtk.Button(label="Turn Off")
        off.add_css_class("flat")
        off.connect("clicked", lambda _b: self._switch(False))
        top.append(off)
        left.append(top)
        self.call = CallPanel(self)
        left.append(self.call)
        add = Gtk.Box(spacing=6)
        self.name = Gtk.Entry(placeholder_text="Add a friend by Minecraft name", hexpand=True, max_length=16)
        self.name.connect("activate", lambda _e: self._add())
        add.append(self.name)
        button = Gtk.Button(label="Add")
        button.connect("clicked", lambda _b: self._add())
        add.append(button)
        left.append(add)
        self.people = self._list(left)
        paned.set_start_child(left)

        right = self._column()
        right.append(self._heading("Open Worlds and Parties"))
        self.worlds = self._list(right)
        bar = Gtk.Box(spacing=6)
        bar.append(self._heading("Chat"))
        self.chat_model = Gtk.StringList()
        self.chat_pick = Gtk.DropDown(model=self.chat_model, tooltip_text="Who you write to")
        self.chat_pick.connect("notify::selected", lambda *_a: None if self.filling else self._show_chat())
        bar.append(self.chat_pick)
        self.safety = Gtk.Button(visible=False, tooltip_text="Who can read your messages")
        self.safety.add_css_class("flat")
        self.safety.connect("clicked", lambda _b: self._about_safety())
        bar.append(self.safety)
        right.append(bar)
        self.log = Gtk.TextView(
            editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8, top_margin=6, bottom_margin=6
        )
        self.log_scroll = Gtk.ScrolledWindow(vexpand=True, child=self.log)
        self.log_scroll.add_css_class("card")
        right.append(self.log_scroll)
        self.text = Gtk.Entry(placeholder_text="Write a message and press Enter", max_length=256)
        self.text.connect("activate", lambda _e: self._say())
        right.append(self.text)
        paned.set_end_child(right)
        return paned

    @staticmethod
    def _column() -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=14, margin_bottom=14, margin_start=14, margin_end=14)
        box.set_size_request(320, -1)
        return box

    @staticmethod
    def _heading(text: str) -> Gtk.Label:
        label = Gtk.Label(label=text, xalign=0, hexpand=True)
        label.add_css_class("heading")
        return label

    @staticmethod
    def _list(parent: Gtk.Box) -> Gtk.ListBox:
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
        box.add_css_class("boxed-list")
        parent.append(Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=box))
        return box

    # Connection

    def _switch(self, on: bool) -> None:
        self.win.cfg.friends = on
        if on and self.win.discord:
            self.win.handle_links()
        save_config(self.win.paths, self.win.cfg)
        self.refresh()

    def refresh(self) -> None:
        """Connects or disconnects to match the settings and the active player."""
        cfg = self.win.cfg
        self.set_visible_child_name("on" if cfg.friends else "off")
        if self.client and (not cfg.friends or self.account != cfg.active_account):
            self.client.stop()
            self.client = None
            self.chats.clear()
            self.unread.clear()
            self.news = friends.News()
            self.call.over()
            self._set_state({})
        if cfg.friends and self.client is None:
            name = self.account = cfg.active_account

            def _on_main(show: Callable[[Any], None]) -> Callable[[Any], None]:
                # `client` is this connection: one that was replaced has nothing to say any more
                return lambda value: GLib.idle_add(lambda: (show(value) if self.client is client else None, False)[1])

            client = self.client = friends.FriendsClient(
                cfg.friends_server,
                lambda: ensure_fresh_account(self.win.paths, cfg, username=name),
                _on_main(self._on_message),
                _on_main(self._on_status),
                self.win.paths.root,
            )

    def close(self) -> None:
        self.call.over()
        if self.client:
            self.client.stop()
            self.client = None

    def _on_status(self, text: str) -> None:
        self.status.set_text(text)
        self.status.set_tooltip_text(text)
        if not text.startswith("Online"):
            self.call.over()
            self.news.lost(time.monotonic())
            self._set_state({})

    def _on_message(self, message: Dict[str, Any]) -> None:
        kind = message.get("t")
        if kind == "welcome":
            self.me, self.site = message["id"], message.get("clips") or ""
        elif kind == "state":
            gone = {(kind, p["id"]) for kind in ("requests", "invites") for p in self.state.get(kind, [])}
            self._set_state(message)
            for kind, who in gone - {(kind, p["id"]) for kind in ("requests", "invites") for p in message.get(kind, [])}:
                self.win.notifier.withdraw(f"{kind}-{who}")  # answered, here or in the game
            for kind, person in self.news.update(message, time.monotonic()):
                self._tell(kind, person)
        elif kind == "mods":
            if self.question and self.question[0] == message["id"]:
                then, self.question = self.question[1], None
                then(message["mods"] or [])
        elif kind == "say":
            self._said(message)
        elif kind == "device":
            self._new_device(message)
        elif kind in ("note", "error"):
            self.notice(message["text"])
        elif kind == "knocked":
            self.join_soon(message["id"], sure=False)
        elif kind == "gift" and message["what"] == "clip":
            text = f"shared a clip: {self.site}/clip/{message['id']}"
            self._said({"from": message["from"], "to": PARTY, "name": message["owner"], "at": int(time.time()), "text": text})
        elif kind == "gift":
            what = "a picture" if message["what"] == "picture" else f"the place \"{message['name']}\" for the title screen"
            self._said({"from": message["from"], "to": PARTY, "name": message["owner"], "at": int(time.time()), "text": f"shared {what}. Open it in the game"})
        elif kind == "follow":
            self._leader_went(message)
        elif kind == "link":
            self._open_page(message["url"])
        else:
            self.call.on_message(message)

    def call_changed(self) -> None:
        """Whom you can call depends on who is in the call."""
        self._set_state(self.state)

    def _tell(self, kind: str, person: Dict[str, Any]) -> None:
        who, name = person["id"], person["name"]
        if kind == "online":
            about = {"game": "In the game", "hosting": "Hosting a world"}.get(person["status"], "")
            self.win.tell(kind, f"online-{who}", f"{name} is online", about, lambda _button: self._show_chat_of(who), brief=True)
            return
        title, yes, accept, decline = {
            "requests": (f"{name} wants to be friends", "Accept", "accept", "decline"),
            "invites": (f"{name} invites you to a party", "Join", "enter", "refuse"),
        }[kind]

        def _click(button: str) -> None:
            if button == "no":
                self.do(decline, id=who)
                return
            self._to_front()
            if button == "yes":
                self.do(accept, id=who)

        self.win.tell("requests", f"{kind}-{who}", title, "", _click, (("yes", yes), ("no", "No")), "message-new-instant")

    def _to_front(self) -> None:
        self.win.stack.set_visible_child(self)

    def _show_chat_of(self, who: str) -> None:
        self._to_front()
        if who in self.chat_ids:
            self._open_chat(who)

    def notice(self, text: str, label: str = "", click: Optional[Callable[[], None]] = None) -> None:
        if self.toast:
            self.toast.dismiss()  # they would wait for each other, and be old news
        self.toast = self.win.show_toast(text)
        if click:
            self.toast.set_button_label(label)
            self.toast.set_timeout(6)
            self.toast.connect("button-clicked", lambda _t: click())

    # Friends, party and worlds

    def do(self, kind: str, /, **data: Any) -> None:
        if not (self.client and self.client.do(kind, **data)):
            self.notice("Friends is not connected.")

    def _add(self) -> None:
        name = self.name.get_text().strip()
        if name:
            self.do("add", name=name)
            self.name.set_text("")

    def _set_state(self, state: Dict[str, Any]) -> None:
        self.state = state
        people, worlds = self.people, self.worlds
        people.remove_all()
        worlds.remove_all()
        hosts = {w["host"]: w for w in state.get("worlds", [])}

        def _order(label: str, kind: str, who: Dict[str, Any]) -> Tuple[str, Callable[[], None]]:
            return label, lambda: self.do(kind, id=who["id"])

        for p in state.get("requests", []):
            self._row(people, p["name"], "Wants to be friends", _order("Accept", "accept", p), _order("No", "decline", p))
        for p in state.get("invites", []):
            self._row(people, p["name"], "Invites you to a party", _order("Join", "enter", p), _order("No", "refuse", p))
        party = state.get("party", [])
        group = state.get("group") or {}
        if "parties" in state and (not party or party[0]["id"] == self.me):
            people.append(self._party_switch(group))
        voice = group.get("voice", [])
        if "voice" in group:
            self._voice_row(voice, {p["id"]: p["name"] for p in party})
        for i, p in enumerate(party):
            mine = p["id"] == self.me
            leads = party[0]["id"] == self.me
            actions = [_order("Leave", "leave", p)] if mine else [_order("Remove", "kick", p)] if leads else []
            if not mine and not group.get("public") and not self.call.busy(p["id"]) and all(f["id"] != p["id"] for f in state.get("friends", [])):
                actions.insert(0, ("Call", lambda who=p["id"]: self.call.call(who)))
            self._row(people, p["name"], "Party" + (" leader" if i == 0 else "") + (" • in voice" if p["id"] in voice else "") + _hears(p), *actions)
        members = {p["id"] for p in party}
        for p in state.get("friends", []):
            actions = []
            if p["id"] in hosts:
                actions.append(("Join", lambda w=hosts[p["id"]]: self._join(w)))
            elif p["status"] != "offline" and p["id"] not in members:
                actions.append(_order("Party", "invite", p))
            if p["status"] != "offline" and not self.call.busy(p["id"]):
                actions.append(("Call", lambda who=p["id"]: self.call.call(who)))
            actions.append(("Chat", lambda who=p["id"]: self._open_chat(who)))
            row = self._row(people, p["name"], "On the website" if p.get("web") else STATUS.get(p["status"], ""), *actions)
            row.add_suffix(self._more(p))
        for p in state.get("sent", []):
            self._row(people, p["name"], "Hasn't answered yet", _order("Take Back", "decline", p))
        for p in state.get("blocked", []):
            self._row(people, p["name"], "Blocked", _order("Unblock", "unblock", p))
        if people.get_row_at_index(0) is None:
            self._row(people, "No friends yet" if state else "Not connected", "Add someone by their Minecraft name" if state else "")
        if state.get("web"):
            people.append(self._website_row(state["web"]))

        for w in state.get("worlds", []):
            if w["host"] != self.me:
                about = f"{w['name']} • {w['players']}/{w['most']} • {w['version']}" + ("" if w["friend"] else " • Public")
                self._row(worlds, w["title"], about, ("Join", lambda w=w: self._join(w)))
        for p in state.get("parties", []):
            about = f"{p['members']} of {p['most']} • It goes where its leader goes"
            self._row(worlds, f"{p['name']}'s party", about, ("Join", lambda p=p: self.do("join", code=p["code"])))
        if worlds.get_row_at_index(0) is None:
            self._row(worlds, "No open worlds right now", "Host yours in the game: pause menu, Pi Friends, Worlds")
        self._fill_chats()
        self._mark()

    def _row(self, box: Gtk.ListBox, title: str, about: str, *actions: Tuple[str, Callable[[], None]]) -> Adw.ActionRow:
        row = Adw.ActionRow(title=title, subtitle=about, use_markup=False)
        for label, click in actions:
            button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            if label in ("Join", "Accept"):
                button.add_css_class("suggested-action")
            button.connect("clicked", lambda _b, click=click: click())
            row.add_suffix(button)
        box.append(row)
        return row

    def _website_row(self, web: Dict[str, Any]) -> Adw.ActionRow:
        """Sign up for the website: a Discord account that belongs to this player."""
        name, host = web["discord"], web["site"].split("//")[-1]
        row = Adw.ActionRow(
            title="Website and Discord",
            subtitle=f"{name} signs in as you on {host}" if name else f"Link Discord to write and call from {host}",
            use_markup=False,
        )
        buttons = [("Open", lambda: self._open_page(web["site"])), ("Unlink", lambda: self.do("unlink"))]
        for label, click in buttons if name else [("Link Discord", lambda: self.do("link"))]:
            button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _b, click=click: click())
            row.add_suffix(button)
        return row

    def _open_page(self, url: str) -> None:
        """In the browser. The address comes from the friends server, so it must really be a web page."""
        if not friends.is_web_page(url):
            self.notice("The friends server sent a strange address.")
            return

        def _opened(launcher: Gtk.UriLauncher, result: Gio.AsyncResult) -> None:
            try:
                launcher.launch_finish(result)
            except GLib.Error as exc:
                self.notice(f"Could not open the browser: {exc.message}")

        Gtk.UriLauncher.new(url).launch(self.win, None, _opened)

    def _voice_row(self, voice: List[str], names: Dict[str, str]) -> None:
        about = ", ".join("You" if i == self.me else names.get(i, "?") for i in voice) or "Everyone in the party can join and talk"
        actions = []
        if self.me not in voice:
            actions.append(("Join", lambda: self.do("voice", on=True)))
        elif self.call.busy(self.me):
            actions.append(("Leave", self.call.hang_up))
        else:
            about += " • Yours is in the game"
        self._row(self.people, "Party Voice Chat", about, *actions)

    def _party_switch(self, group: Dict[str, Any]) -> Adw.ActionRow:
        public, most = bool(group.get("public")), int(group.get("most", 4))
        row = Adw.ActionRow(title="Public Party", subtitle="Anyone here can see and join it", use_markup=False)
        size = Gtk.DropDown.new_from_strings([f"{n} players" for n in range(2, 9)])
        size.set_valign(Gtk.Align.CENTER)
        size.set_selected(most - 2)
        switch = Gtk.Switch(active=public, valign=Gtk.Align.CENTER)

        def _changed(*_args: object) -> None:
            self.do("party", public=switch.get_active(), most=size.get_selected() + 2)

        switch.connect("notify::active", _changed)
        if group:
            size.connect("notify::selected", _changed)
            row.add_suffix(size)
        row.add_suffix(switch)
        return row

    def public_party(self) -> Optional[Dict[str, Any]]:
        """For Discord."""
        group, party = self.state.get("group") or {}, self.state.get("party") or []
        if not group.get("public"):
            return None
        link = discord_status.party_link(self.win.cfg.friends_server, group["code"])
        # the id is not the code itself: everyone on Discord could read it, also after the party became private
        return {"id": f"pimc-{party[0]['id'][:16]}", "members": len(party), "most": group["most"], "link": link}

    def join_party(self, code: str, world: bool = False) -> None:
        """From a link. A web page can open those too, so this asks first."""
        self._to_front()
        if not self.win.cfg.friends:
            self.notice("Turn on Friends first, then open the link again.")
            return
        until = time.monotonic() + 20

        def _try() -> bool:
            if not self.state:
                if time.monotonic() > until:
                    self.notice("Friends is not connected.")
                    return False
                return True
            if not world and (self.state.get("group") or {}).get("code") == code:
                return False
            name = next((p["name"] + "'s party" for p in self.state.get("parties", []) if p["code"] == code), "this party")
            about = "The party goes to the servers and worlds that its leader joins. You can say no each time."
            if world:
                name, about = "this world", "This link opens the world of another player, who then sees your name."
            dlg = Adw.AlertDialog(heading=f"Join {name}?", body=about)
            dlg.add_response("cancel", "Cancel")
            dlg.add_response("join", "Join")
            dlg.set_response_appearance("join", Adw.ResponseAppearance.SUGGESTED)
            dlg.connect("response", lambda _d, response: self.do("knock" if world else "join", code=code) if response == "join" else None)
            dlg.present(self.win)
            return False

        if _try():
            GLib.timeout_add(500, _try)

    def _leader_went(self, goal: Dict[str, Any]) -> None:
        """The game follows by itself. Without one, this offers to start it."""
        if self.win.game_process is not None or any(p["id"] == self.me and p["status"] in ("game", "hosting") for p in self.state.get("party", [])):
            return
        world = next((w for w in self.state.get("worlds", []) if w["host"] == goal["host"]), None)
        where = goal["address"] or (f"{world['name']}'s world" if world else "a world")

        def _go(_button: str = "") -> None:
            self._to_front()
            if self.win.game_process is not None or self.win.is_busy:
                self.notice("Something is already running. Try again when it is done.")
            elif goal["host"]:
                self.join_soon(goal["host"])
            else:
                self._with_profile(goal["version"], f"The server {goal['name']} is on", lambda p: self.win.join_server(p, goal["address"]))

        about = f"Minecraft {goal['version']}" + (". That server sees your internet address" if goal["address"] else "")
        self.win.tell("requests", "follow", f"{goal['name']}'s party is going to {where}", about, _go, (("yes", "Go Along"),), "message-new-instant")

    def _more(self, person: Dict[str, Any]) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        popover = Gtk.Popover(child=box)
        for label, kind in (("Remove Friend", "remove"), ("Block", "block")):
            button = Gtk.Button(label=label)
            button.add_css_class("flat")
            button.connect("clicked", lambda _b, kind=kind: (popover.popdown(), self.do(kind, id=person["id"])))
            box.append(button)
        more = Gtk.MenuButton(icon_name="view-more-symbolic", valign=Gtk.Align.CENTER, popover=popover, tooltip_text="Remove or block")
        more.add_css_class("flat")
        return more

    def _mark(self) -> None:
        """The number on the tab: requests, invitations and unread chats."""
        if self.tab is not None:
            self.tab.set_badge_number(len(self.state.get("requests", [])) + len(self.state.get("invites", [])) + len(self.unread))

    # Joining

    def join_soon(self, host: str, sure: bool = True) -> None:
        """Pi Client asks for this before it closes the game: join again, with the mods of that world. `sure`: see _join."""
        self._to_front()
        until = time.monotonic() + 90

        def _try() -> bool:
            world = next((w for w in self.state.get("worlds", []) if w["host"] == host), None)
            if world is not None and not self.win.is_busy and (self.win.game_process is None or not sure):
                self._join(world, sure=sure)
                return False
            if time.monotonic() > until:
                self.notice("That world is not open any more, or Minecraft is still running.")
                return False
            return True

        GLib.timeout_add(500, _try)

    def _join(self, world: Dict[str, Any], sure: bool = False) -> None:
        """`sure`: the player saw the names of the mods and wants them."""
        win = self.win
        if win.game_process is not None:
            self._ask_mods(world["host"], lambda mods: self._check_mods(win.played or win.cfg.active_profile(), world, mods, sure))
            return
        self._with_profile(
            world["version"], f"{world['name']}'s world", lambda p: self._ask_mods(world["host"], lambda mods: self._check_mods(p, world, mods, sure))
        )

    def _with_profile(self, version: str, where: str, then: Callable[[Profile], None]) -> None:
        """One that has Pi Client for this version. Offers to make it."""
        win = self.win
        profile = friends.profile_for(win.cfg, version)
        if profile is not None:
            then(profile)
            return
        reason = unavailable_reason("fabric", version)
        if reason:
            self.notice(f"This launcher can't join with Minecraft {version}. {reason}")
            return
        dlg = Adw.AlertDialog(
            heading="New Profile Needed",
            body=f"{where} uses Minecraft {version}. Create a profile with Fabric and Pi Client for it, and join?",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("create", "Create and Join")
        dlg.set_response_appearance("create", Adw.ResponseAppearance.SUGGESTED)

        def _on_response(_d: Adw.AlertDialog, response: str) -> None:
            if response == "create":
                name = f"Friends {version}"
                new = Profile(id=unique_profile_id(win.paths, win.cfg, name), name=name, mc_version=version, loader="fabric", pi_client=True)
                win.cfg.profiles.append(new)
                then(new)

        dlg.connect("response", _on_response)
        dlg.present(win)

    def _ask_mods(self, host: str, then: Callable[[List[Dict[str, Any]]], None]) -> None:
        """An older game or friends server doesn't tell the mods. Then `then` gets none, and joining goes on without."""
        question = self.question = (host, then)

        def _late() -> bool:
            if self.question is question:
                self.question = None
                then([])
            return False

        self.do("wants", id=host)
        GLib.timeout_add(4000, _late)

    def _check_mods(self, profile: Profile, world: Dict[str, Any], mods: List[Dict[str, Any]], sure: bool) -> None:
        win = self.win
        running = win.game_process is not None

        def _go(flags: List[str]) -> None:
            if win.game_process is not None:
                self.do("go", id=world["host"])
            else:
                win.join_friend(profile, world["host"], flags)

        if not mods:
            _go([])
            return
        have = world_mods.installed(win.paths.game_dir(profile) / "mods") if profile.loader == "fabric" else {}
        if running:
            have.update(win.visiting)

        def _look() -> None:
            try:
                plan = world_mods.plan(have, mods, world["version"])
            except (OSError, ValueError, KeyError) as exc:
                text = f"Could not look for the mods of that world: {exc}"
                GLib.idle_add(lambda: (self.notice(text), False)[1])
                return
            GLib.idle_add(lambda: (_ask(plan), False)[1])

        def _ask(plan: world_mods.Plan) -> None:
            if not plan.get and not plan.unknown:
                _go([])
            elif sure and not plan.unknown:
                _get(plan)
            else:
                win.ask_about_mods(
                    f"{world['name']}'s World Needs Mods",
                    "They are loaded for this visit only, your mods folder stays as it is. Mods are programs: only join people you trust.",
                    plan.get,
                    plan.unknown,
                    "Restart Minecraft and Join" if running else "Get Mods and Join" if plan.get else "Join Anyway",
                    lambda: _get(plan),
                )

        def _get(plan: world_mods.Plan) -> None:
            def _download() -> None:
                try:
                    flags = world_mods.prepare(win.paths, profile, plan, win._set_progress)
                except (OSError, RuntimeError, ValueError) as exc:
                    text = f"Could not get the mods: {exc}"
                    GLib.idle_add(lambda: (self.notice(text), False)[1])
                    return
                GLib.idle_add(lambda: (_ready(flags), False)[1])

            def _ready(flags: List[str]) -> None:
                visiting = {mod.id: mod.version for mod in plan.get}
                # what the host says is what Fabric will say, Modrinth's name for a version is often different
                visiting.update({m["id"]: m["version"] for m in mods if m["id"] in visiting})

                def _start() -> None:
                    win.join_friend(profile, world["host"], flags, visiting)

                win.when_game_is_over(_start)

            threading.Thread(target=_download, daemon=True).start()

        self.notice("Checking the mods of that world…")
        threading.Thread(target=_look, daemon=True).start()

    # Chat

    def _fill_chats(self) -> None:
        now = self._chat()
        names = {p["id"]: p["name"] for p in self.state.get("friends", [])}
        if self.state.get("party"):
            names = {PARTY: "Party", **names}
        self.chat_ids = list(names)
        self.filling = True
        self.chat_model.splice(0, self.chat_model.get_n_items(), [n + (" •" if i in self.unread else "") for i, n in names.items()])
        if now in names:
            self.chat_pick.set_selected(self.chat_ids.index(now))
        self.filling = False
        self.text.set_sensitive(bool(names))
        self._show_chat()

    def _chat(self) -> str:
        index = self.chat_pick.get_selected()
        return self.chat_ids[index] if index < len(self.chat_ids) else ""

    def _open_chat(self, who: str) -> None:
        self.chat_pick.set_selected(self.chat_ids.index(who))
        self.text.grab_focus()

    def _on_screen(self) -> bool:
        return self.win.stack.get_visible_child() is self and self.win.get_mapped() and self.win.is_active()

    def shown(self) -> None:
        self._show_chat()

    def _show_chat(self) -> None:
        chat = self._chat()
        self.safety.set_visible(bool(chat and self.state and self.client))
        if self.safety.get_visible():
            self.safety.set_label("Encrypted" if self.client.safe(chat) else "Not encrypted")
        self.log.get_buffer().set_text("\n".join(self.chats.get(chat, [])))
        GLib.idle_add(lambda: (self.log_scroll.get_vadjustment().set_value(1e9), False)[1])
        if self._on_screen() and chat in self.unread:
            self.unread.discard(chat)
            self.win.notifier.withdraw(f"chat-{chat}")
            self._fill_chats()
            self._mark()

    def _said(self, message: Dict[str, Any]) -> None:
        mine = message["from"] == self.me
        chat = PARTY if message["to"] == PARTY else message["to"] if mine else message["from"]
        clock = GLib.DateTime.new_from_unix_local(message["at"]).format("%H:%M")
        lines = self.chats.setdefault(chat, [])
        lines.append(f"{clock}  {'You' if mine else message['name']}: {message['text']}{' (not encrypted)' if message.get('odd') else ''}")
        del lines[:-LONGEST_CHAT]
        if not mine and not (self._on_screen() and chat == self._chat()):
            self.unread.add(chat)
            title = message["name"] + (" to the party" if chat == PARTY else "")
            self.win.tell(
                "messages", f"chat-{chat}", title, message["text"], lambda _button: self._show_chat_of(chat), sound="message-new-instant"
            )
        self._fill_chats()
        self._mark()

    def _about_safety(self) -> None:
        chat, client = self._chat(), self.client
        if not chat or not client:
            return
        safe, body = client.safe(chat), client.about(chat)
        if safe and chat != PARTY and client.circle:
            body += (
                f"\n\nYour code with {self._name_of(chat)}:\n{client.circle.code(chat)}\n\n"
                "If they see the same numbers, in the launcher, the game or on the website, nobody is in between."
            )
        dlg = Adw.AlertDialog(heading="Encrypted" if safe else "Not Encrypted", body=body)
        dlg.add_response("ok", "OK")
        dlg.present(self.win)

    def _name_of(self, who: str) -> str:
        return next((p["name"] for p in self.state.get("friends", []) if p["id"] == who), "them")

    def _new_device(self, message: Dict[str, Any]) -> None:
        """Whoever got into an account could read along with a device of their own."""
        if message["mine"]:
            self.notice("A new device of yours can read your messages now. If that wasn't you, unlink Discord in the launcher")
            return
        text = f"{message['name']} has a new device. Compare your codes if you want to be sure"
        if any(p["id"] == message["id"] for p in self.state.get("friends", [])):
            self.chats.setdefault(message["id"], []).append(text)
            self._show_chat()
        self.notice(text)

    def _say(self) -> None:
        text, chat = self.text.get_text().strip(), self._chat()
        if text and chat:
            self.do("say", to=chat, text=text)
            self.text.set_text("")
