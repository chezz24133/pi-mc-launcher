"""What the developer's own menu may ask the friends server for. That menu is a separate mod and not in this repository.

Three things are needed, and all are checked here, so a copied or self-made menu can do nothing:
a login that Mojang confirms, the one account this was set up for, and the long password inside of that mod. The password is
never sent: the menu only proves that it knows it, in a way that is worth nothing a second time.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional

FILE = "dev_key"
MOST_SHOWN = 200
LONGEST_MESSAGE = 200


def make_key(folder: Path, owner: str) -> None:
    """A new password for this account. A menu with an older one stops working."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = folder / (FILE + ".part")
    part.unlink(missing_ok=True)
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump({"owner": owner, "key": secrets.token_hex(128)}, file)
    part.replace(folder / FILE)


def answer(key: str, proof: str, player: str) -> str:
    """proof is different for every sign-in."""
    return hmac.new(key.encode(), f"pi-dev-menu {proof} {player}".encode(), hashlib.sha256).hexdigest()


def knows_key(folder: Path, proof: str, player: str, told: Any) -> bool:
    try:
        saved = json.loads((folder / FILE).read_text())
        key, owner = saved["key"], saved["owner"]
    except (OSError, ValueError, KeyError, TypeError):
        return False  # never set up
    if not isinstance(key, str) or len(key) < 64 or not isinstance(told, str) or not re.fullmatch(r"[0-9a-f]{64}", told):
        return False
    return hmac.compare_digest(answer(key, proof, player), told) and player == owner


class Refused(Exception):
    """Shown in the menu."""


class DevMenu:
    """The orders of one menu. server is the FriendsServer."""

    def __init__(self, server: Any, owner: str) -> None:
        self.server, self.store, self.owner = server, server.store, owner

    def order(self, order: Any) -> Dict[str, Any]:
        kind = order.get("t") if isinstance(order, dict) else None
        if kind == "look":
            return self.look(order)
        act = getattr(self, "do_" + str(kind), None)
        if act is None:
            raise Refused("This friends server doesn't know that yet.")
        text = act(order)
        print(f"dev menu: {kind}: {text}", flush=True)
        return {"t": "done", "text": text}

    # Looking. Messages are not in here: nobody but the two who write to each other can read those

    def look(self, order: dict) -> Dict[str, Any]:
        find = str(order.get("find") or "")[:16].lower()
        friends = dict(self.store.all("SELECT a, count(*) FROM friends GROUP BY a"))
        rows = [r for r in self.store.all("SELECT id, name, banned FROM players") if find in r[1].lower()]
        rows.sort(key=lambda r: (r[0] not in self.server.online, r[1].lower()))
        people = [{**self._person(i, name), "banned": bool(banned), "friends": friends.get(i, 0)} for i, name, banned in rows[:MOST_SHOWN]]
        answer = {
            "t": "people",
            "people": people,
            "found": len(rows),
            "online": len(self.server.online),
            "total": self.store.count("SELECT count(*) FROM players"),
            "one": None,
        }
        who = order.get("id")
        if isinstance(who, str) and self.store.count("SELECT count(*) FROM players WHERE id=?", who):
            answer["one"] = self._everything(who)
        return answer

    def _person(self, player: str, name: Optional[str] = None) -> Dict[str, Any]:
        status = "website" if self.server._on_the_web(player) else self.server._status(player)
        return {"id": player, "name": name or self.store.name(player), "status": status}

    def _people(self, ids: Any) -> List[dict]:
        found = [self._person(i) for i in ids]
        return sorted(found, key=lambda p: (p["status"] == "offline", p["name"].lower()))

    def _everything(self, player: str) -> Dict[str, Any]:
        party, call, world = (d.get(player) for d in (self.server.parties, self.server.calls, self.server.worlds))
        return {
            **self._person(player),
            "banned": self.store.banned(player),
            "friends": self._people(self.store.friends(player)),
            "requests": self._people(self.store.ids("SELECT sender FROM requests WHERE receiver=?", player)),
            "sent": self._people(self.store.ids("SELECT receiver FROM requests WHERE sender=?", player)),
            "blocked": self._people(self.store.ids("SELECT b FROM blocks WHERE a=?", player)),
            "party": [self._person(i) for i in party.members] if party else [],
            "call": [self._person(i) for i in call.members] if call else [],
            "world": f"{world.title}, {world.players}/{world.most} players, {world.version}" if world else "",
        }

    # Changing something

    def _who(self, order: dict, key: str = "id") -> str:
        who = order.get(key)
        if not isinstance(who, str) or not self.store.count("SELECT count(*) FROM players WHERE id=?", who):
            raise Refused("There is no such player.")
        return who

    def _two(self, order: dict) -> tuple:
        a, b = self._who(order), self._who(order, "other")
        if a == b:
            raise Refused("That is the same player twice.")
        return a, b, self.store.name(a), self.store.name(b)

    def do_befriend(self, order: dict) -> str:
        a, b, first, second = self._two(order)
        if b in self.store.friends(a):
            raise Refused(f"{first} and {second} are friends already.")
        if self.store.blocked(a, b):
            raise Refused(f"One of them blocked the other, so {first} and {second} can't be friends.")
        self.server._befriend(a, b)
        for player, other in ((a, second), (b, first)):
            self.server._tell(player, "note", text=f"{other} is now your friend")
        return f"{first} and {second} are friends now"

    def do_unfriend(self, order: dict) -> str:
        """Also takes back requests between the two."""
        a, b, first, second = self._two(order)
        self.server._part(a, b)
        return f"{first} and {second} are not friends any more"

    def do_call(self, order: dict) -> str:
        """Rings like every other call, and only the player can answer it."""
        other = self._who(order)
        games = self.server._games(self.owner)
        if not games:
            raise Refused("Turn on Friends in Pi Client first. The call goes through it.")
        if other == self.owner:
            raise Refused("That is you.")
        if self.store.blocked(self.owner, other):
            raise Refused("One of you blocked the other.")
        self.server._ring(games[-1], other)
        return f"Calling {self.store.name(other)}"

    def do_endcall(self, order: dict) -> str:
        player = self._who(order)
        if player not in self.server.calls:
            raise Refused(f"{self.store.name(player)} is not in a call.")
        self.server._hang_up(player)
        return f"{self.store.name(player)} is out of the call"

    def do_endparty(self, order: dict) -> str:
        player = self._who(order)
        if player not in self.server.parties:
            raise Refused(f"{self.store.name(player)} is not in a party.")
        self.server._leave(player)
        return f"{self.store.name(player)} is out of the party"

    def do_message(self, order: dict) -> str:
        text = self.server.clean(order.get("text"), LONGEST_MESSAGE)
        if not text:
            raise Refused("Write something first.")
        everyone = order.get("id") == "everyone"
        players = list(self.server.online) if everyone else [self._who(order)]
        for player in players:
            if not self.server._tell(player, "note", text="Message from the developer: " + text):
                raise Refused(f"{self.store.name(player)} is offline.")
        return f"Sent to everyone online ({len(players)})" if everyone else f"Sent to {self.store.name(players[0])}"

    def do_ban(self, order: dict) -> str:
        player = self._who(order)
        if player == self.owner:
            raise Refused("You can't ban yourself.")
        self.store.db.execute("UPDATE players SET banned=1 WHERE id=?", (player,))
        for connection in list(self.server.online.get(player, ())):
            connection.socket.close("You are banned from this server.")
        return f"{self.store.name(player)} is banned"

    def do_unban(self, order: dict) -> str:
        player = self._who(order)
        self.store.db.execute("UPDATE players SET banned=0 WHERE id=?", (player,))
        return f"{self.store.name(player)} is not banned any more"
