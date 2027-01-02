"""What is playing on Windows, from the media controls that Windows itself shows above its volume slider.

They are only reachable through the Windows Runtime, which Windows PowerShell can use. It runs while someone looks.
"""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from gi.repository import GLib

from ..core.bundle import child_env
from .music import PICTURES, Player, Players
from ..core.system import NO_WINDOW

LINGER = 30  # seconds after the last look
REPEATS = {"None": "None", "Track": "Track", "List": "Playlist"}
APPS = {
    "308046b0af4a39cb": "Firefox", "msedge": "Edge", "chrome": "Chrome", "brave": "Brave", "opera": "Opera", "spotify": "Spotify",
    "zunemusic": "Media Player", "zunevideo": "Films & TV", "vlc": "VLC", "itunes": "iTunes", "applemusic": "Apple Music",
}  # fmt: skip
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$task = [WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Get-Answer($operation, $type) {
    $t = $task.MakeGenericMethod($type).Invoke($null, @($operation))
    if ($t.Wait(5000)) { $t.Result }
}
$managers = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$facts = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
$modes = [Windows.Media.MediaPlaybackAutoRepeatMode, Windows.Media, ContentType = WindowsRuntime]
$pictures = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType = WindowsRuntime]
$input_stream = [Windows.Storage.Streams.IInputStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$reader = [IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead', [Type[]]@($input_stream))
$utf8 = New-Object Text.UTF8Encoding $false
$in = New-Object IO.StreamReader ([Console]::OpenStandardInput()), $utf8
$out = New-Object IO.StreamWriter ([Console]::OpenStandardOutput()), $utf8
$out.AutoFlush = $true
$manager = Get-Answer ($managers::RequestAsync()) $managers
$covers = @{}
$line = $in.ReadLineAsync()
while ($true) {
    $sessions = [ordered]@{}
    $found = @()
    foreach ($s in $manager.GetSessions()) {
        try {
            $id = $s.SourceAppUserModelId
            while ($sessions.Contains($id)) { $id += '#' }
            $sessions[$id] = $s
            $about = Get-Answer ($s.TryGetMediaPropertiesAsync()) $facts
            $info = $s.GetPlaybackInfo()
            $can = $info.Controls
            $line_of = $s.GetTimelineProperties()
            $at = $line_of.Position - $line_of.StartTime
            $playing = $info.PlaybackStatus -eq 'Playing'
            if ($playing -and $line_of.LastUpdatedTime.Year -gt 2000) { $at += [DateTimeOffset]::Now - $line_of.LastUpdatedTime }
            $found += @{
                id = $id; title = $about.Title; artist = $about.Artist; album = $about.AlbumTitle; playing = $playing
                at = [long]$at.TotalMilliseconds; length = [long]($line_of.EndTime - $line_of.StartTime).TotalMilliseconds
                rate = $info.PlaybackRate; next = $can.IsNextEnabled; previous = $can.IsPreviousEnabled; seek = $can.IsPlaybackPositionEnabled
                shuffle = $(if ($can.IsShuffleEnabled) { [bool]$info.IsShuffleActive })
                repeat = $(if ($can.IsRepeatEnabled) { [string]$info.AutoRepeatMode })
            }
            # The picture often comes after the title, so look a few times
            $song = $about.Title + '|' + $about.Artist + '|' + $about.AlbumTitle
            if (-not $covers[$id] -or $covers[$id].song -ne $song) { $covers[$id] = @{ song = $song; looks = 0 } }
            $covers[$id].looks += 1
            if ($about.Thumbnail -and @(1, 3, 8) -contains $covers[$id].looks) {
                $picture = Get-Answer ($about.Thumbnail.OpenReadAsync()) $pictures
                $from = $reader.Invoke($null, @($picture))
                $all = New-Object IO.MemoryStream
                $from.CopyTo($all)
                $from.Dispose()
                if ($all.Length -lt 10000000) {
                    $out.WriteLine((@{ cover = $id; song = $song; data = [Convert]::ToBase64String($all.ToArray()) } | ConvertTo-Json -Compress))
                }
            }
        } catch { $out.WriteLine((@{ error = [string]$_ } | ConvertTo-Json -Compress)) }
    }
    $out.WriteLine((@{ players = $found } | ConvertTo-Json -Compress -Depth 4))
    if (-not $line.Wait(1000)) { continue }
    if ($null -eq $line.Result) { break }
    try {
        $order = $line.Result | ConvertFrom-Json
        $s = $sessions[[string]$order.id]
        if ($s) {
            $operation = switch ($order.do) {
                'PlayPause' { $s.TryTogglePlayPauseAsync() }
                'Next' { $s.TrySkipNextAsync() }
                'Previous' { $s.TrySkipPreviousAsync() }
                'SetPosition' { $s.TryChangePlaybackPositionAsync($s.GetTimelineProperties().StartTime.Ticks + [long]$order.value * 10000) }
                'Shuffle' { $s.TryChangeShuffleActiveAsync([bool]$order.value) }
                'LoopStatus' { $s.TryChangeAutoRepeatModeAsync([Enum]::Parse($modes, $order.value)) }
            }
            if ($operation) { [void](Get-Answer $operation ([bool])) }
            Start-Sleep -Milliseconds 250
        }
    } catch { }
    $line = $in.ReadLineAsync()
}
"""


def app_name(app: str) -> str:
    """Windows only gives an ID, such as Spotify.exe or SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify."""
    low = app.lower()
    for part, name in APPS.items():
        if part in low:
            return name
    name = app.rstrip("#").split("\\")[-1].split("!")[0].split("_")[0].removesuffix(".exe").split(".")[-1]
    return name[:1].upper() + name[1:]


class WindowsPlayers(Players):
    def __init__(self, changed: Callable[[], None]) -> None:
        super().__init__(changed, connect=False)
        self._helper: Optional[subprocess.Popen] = None
        self._covers: Dict[str, List[str]] = {}  # of a player: the song and the address of its picture
        self._timer = 0
        self.problem = ""

    def look(self, on: bool) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if not on:
            self._timer = GLib.timeout_add_seconds(LINGER, self._stop)
        elif self._helper is None:
            try:
                self._helper = subprocess.Popen(
                    ["powershell", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
                    env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **NO_WINDOW,
                )  # fmt: skip
            except OSError:
                return
            threading.Thread(target=self._hear, args=(self._helper,), name="music", daemon=True).start()

    def _stop(self) -> bool:
        self._timer = 0
        helper, self._helper = self._helper, None
        if helper:
            try:
                helper.stdin.close()  # then it ends
            except OSError:
                pass
        return False

    def _hear(self, helper: subprocess.Popen) -> None:
        for line in helper.stdout:
            try:
                GLib.idle_add(self._news, helper, json.loads(line))
            except ValueError:
                continue
        helper.wait()
        GLib.idle_add(self._news, helper, None)

    def _news(self, helper: subprocess.Popen, news: Optional[Dict[str, Any]]) -> bool:
        if news is None:
            if self._helper is helper:
                self._helper = None
            return False
        if "error" in news:
            self.problem = str(news["error"])  # one of them ended right then
            return False
        if "cover" in news:
            data = base64.b64decode(news["data"])
            address = "memory:" + hashlib.sha256(data).hexdigest()
            PICTURES.pop(address, None)
            PICTURES[address] = data
            while len(PICTURES) > 8:
                PICTURES.pop(next(iter(PICTURES)))
            self._covers[news["cover"]] = [news["song"], address]
            return False  # the player itself comes right after
        found = news["players"]
        found = [found] if isinstance(found, dict) else found  # a list of one is hard for PowerShell
        different = {p["id"] for p in found} != set(self.all)
        for gone in set(self.all) - {p["id"] for p in found}:
            del self.all[gone]
        for facts in found:
            different = self._read_facts(facts) or different
        if different:
            self._changed()
        return False

    def _read_facts(self, facts: Dict[str, Any]) -> bool:
        """True if there is something new to show."""
        player = self.all.get(facts["id"])
        if player is None:
            player = self.all[facts["id"]] = Player(facts["id"])
            player.app = app_name(facts["id"])
        was, playing, expected = (player.facts, player.song), player.playing, player.position()
        song = "|".join(facts[k] or "" for k in ("title", "artist", "album"))
        about, address = self._covers.get(player.name, ("", ""))
        player.facts = {
            "PlaybackStatus": "Playing" if facts["playing"] else "Paused",
            "Rate": facts["rate"] or 1,
            "CanGoNext": facts["next"],
            "CanGoPrevious": facts["previous"],
            "CanSeek": facts["seek"],
            "Shuffle": facts["shuffle"],
            "LoopStatus": REPEATS.get(facts["repeat"] or ""),
        }
        player.song = {
            "mpris:trackid": "/song",
            "mpris:length": facts["length"] * 1000,
            "mpris:artUrl": address if about == song else "",
            "xesam:title": facts["title"],
            "xesam:artist": facts["artist"],
            "xesam:album": facts["album"],
        }
        player.at, player.told = facts["at"], time.monotonic()
        if player.playing and not playing:
            player.since = player.told
        return was != (player.facts, player.song) or abs(player.position() - expected) > 1500

    def refresh(self) -> None:
        pass  # it asks every second anyway

    def _tell(self, player: Player, what: str, value: Any = None) -> None:
        helper = self._helper
        if helper is None:
            return
        try:
            helper.stdin.write((json.dumps({"id": player.name, "do": what, "value": value}) + "\n").encode())
            helper.stdin.flush()
        except OSError:
            pass  # it has ended

    def _do(self, player: Player, method: str, args: Optional[GLib.Variant] = None) -> None:
        self._tell(player, method, args.unpack()[1] // 1000 if args else None)

    def _set(self, player: Player, name: str, value: GLib.Variant) -> None:
        plain = value.unpack()
        if name == "LoopStatus":
            plain = next(theirs for theirs, ours in REPEATS.items() if ours == plain)
        self._tell(player, name, plain)
