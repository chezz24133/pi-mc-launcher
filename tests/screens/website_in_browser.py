"""The website in real browser windows: log in, write, and call each other and a launcher. Needs Chrome.

Usage: python3 tests/screens/website_in_browser.py [FOLDER FOR PICTURES]
"""

import array
import base64
import itertools
import json
import math
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from test_website import TEXT, WebSocketClient, WebsiteTest, base  # noqa: E402
from pi_mc_launcher.social import calls, secret  # noqa: E402
from pi_mc_launcher.multimedia import media  # noqa: E402

SHOTS = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
CHROME = next((c for c in ("google-chrome", "chromium", "chromium-browser") if subprocess.run(["which", c], capture_output=True).returncode == 0), "")


class Chrome:
    def __init__(self) -> None:
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.process = subprocess.Popen(
            [CHROME, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.folder.name}", "--no-first-run", "--mute-audio",
             "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required",
             "--auto-select-desktop-capture-source=Entire screen", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        port = Path(self.folder.name) / "DevToolsActivePort"
        end = time.monotonic() + 40
        while not port.exists() or len(port.read_text().split()) < 2:
            assert time.monotonic() < end, "Chrome did not start"
            time.sleep(0.2)
        number, path = port.read_text().split()
        self.ws = WebSocketClient(f"ws://127.0.0.1:{number}{path}", "test")
        self.ids = itertools.count(1)
        self.problems: list = []

    def do(self, method: str, session: str = "", **params: object) -> dict:
        number = next(self.ids)
        self.ws.send(TEXT, json.dumps({"id": number, "method": method, "params": params, **({"sessionId": session} if session else {})}).encode())
        while True:
            message = json.loads(self.ws.receive(30)[1])
            wrong = message.get("method") == "Runtime.exceptionThrown" or message.get("params", {}).get("entry", {}).get("level") == "error"
            if wrong:
                self.problems.append(json.dumps(message["params"])[:600])
            if message.get("id") == number:
                assert "error" not in message, (method, message.get("error"))
                return message["result"]

    def close(self) -> None:
        self.ws.close()
        self.process.terminate()
        self.process.wait(10)
        self.folder.cleanup()


class Tab:
    """Its own cookies, like another computer."""

    def __init__(self, chrome: Chrome, url: str, wide: int = 1200, high: int = 760) -> None:
        self.chrome = chrome
        context = chrome.do("Target.createBrowserContext")["browserContextId"]
        target = chrome.do("Target.createTarget", url="about:blank", browserContextId=context)["targetId"]
        self.session = chrome.do("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        for part in ("Runtime", "Log", "Page"):
            self.do(part + ".enable")
        self.size(wide, high)
        self.do("Page.navigate", url=url)

    def size(self, wide: int, high: int) -> None:
        self.do("Emulation.setDeviceMetricsOverride", width=wide, height=high, deviceScaleFactor=1, mobile=wide < 500)

    def do(self, method: str, **params: object) -> dict:
        return self.chrome.do(method, self.session, **params)

    def js(self, code: str) -> object:
        answer = self.do("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True, userGesture=True)
        assert "exceptionDetails" not in answer, (code, answer["exceptionDetails"])
        return answer["result"].get("value")

    def wait(self, code: str, seconds: float = 15) -> object:
        end = time.monotonic() + seconds
        while True:
            try:
                value = self.js(code)
            except AssertionError:
                value = None  # the page is still loading
            if value:
                return value
            assert time.monotonic() < end, (code, self.js("document.body.innerText"), self.chrome.problems[-5:])
            time.sleep(0.15)

    def click(self, text: str, where: str = "body") -> None:
        find = f"[...document.querySelectorAll({json.dumps(where)} + ' :is(button, a)')].find(b => b.checkVisibility() && b.innerText.includes({json.dumps(text)}))"
        self.wait(f"!!{find}")
        self.js(f"{find}.click()")

    def shot(self, name: str) -> None:
        SHOTS.mkdir(parents=True, exist_ok=True)
        (SHOTS / f"{name}.png").write_bytes(base64.b64decode(self.do("Page.captureScreenshot", format="png")["data"]))


class Ear:
    """A launcher in the call: collects what arrives, and sends a tone and a picture."""

    def __init__(self, port: int, ticket: str, keys: secret.CallKeys) -> None:
        self.keys = keys
        self.ws = WebSocketClient(f"ws://127.0.0.1:{port}/media", "test")
        self.ws.send(TEXT, ticket.encode())
        self.got: dict = {}
        self.over = False
        threading.Thread(target=self.listen, daemon=True).start()
        threading.Thread(target=self.speak, daemon=True).start()

    def listen(self) -> None:
        try:
            while True:
                data = self.ws.receive(20)[1]
                assert data[16] > secret.LOCKED, "not encrypted"
                found = self.keys.unlock(data[:16].hex(), data[16], data[17:])
                if found:
                    self.got.setdefault((data[:16].hex(), found[0]), []).append(found[1])
        except OSError:
            pass

    def speak(self) -> None:
        coder, at = calls.Encoder(), 0
        try:
            while not self.over:
                samples = array.array("h", [int(9000 * math.sin((at + i) * 2 * math.pi * 440 / 16000)) for i in range(640)])
                at += 640
                packet = self.keys.lock(calls.VOICE, coder.encode(samples))
                if packet:
                    self.ws.send(2, packet)
                time.sleep(0.04)
        except OSError:
            pass


def main() -> None:
    test = WebsiteTest()
    test.setUp()
    chrome = Chrome()
    try:
        url = test.server.web.site + "/"
        first = Tab(chrome, url)
        first.wait("document.body.innerText.includes('Log in with Discord')")
        first.shot("home")
        first.size(390, 800)
        first.shot("home-phone")
        first.size(1200, 760)
        cat = test.join("Cat", "phone")
        circle = secret.Circle(secret.Device.new())
        circle.me = cat.id
        cat.do("key", key=circle.device.key)
        tabs = {}
        for name, tab in (("Ann", first), ("Bob", None)):
            player = test.join(name, "phone")
            test.link(player, name.lower())
            test.befriend(player, cat)
            if name == "Bob":
                test.befriend(player, ann)  # noqa: F821
            else:
                ann = player  # noqa: F841
            tab = tabs[name] = tab or Tab(chrome, url)
            test.discord.who = name.lower()
            tab.click("Log in with Discord")
            tab.wait(f"document.getElementById('status')?.textContent === 'Online as {name}'")
        a, b = tabs["Ann"], tabs["Bob"]
        for player in list(test.players):
            if player is not cat:
                player.ws.close()
        print("Both are logged in", flush=True)
        a.wait("[...document.querySelectorAll('#people small')].some(x => x.textContent === 'On the website')")
        a.shot("dashboard")

        a.click("Bob", "#people")
        a.js("document.querySelector('#write input').value = '<img src=x onerror=alert(1)> hi Bob'; document.querySelector('#write button').click()")
        b.wait("document.querySelector('#people .new')?.textContent === '1'")
        b.click("Ann", "#people")
        b.wait("document.getElementById('log').innerText.includes('<img src=x onerror=alert(1)> hi Bob')")
        b.js("document.querySelector('#write input').value = 'hi Ann'; document.querySelector('#write button').click()")
        a.wait("document.getElementById('log').innerText.includes('hi Ann')")
        for tab in (a, b):
            tab.wait("document.getElementById('safety').textContent === 'Encrypted for the two of you'")
        codes = []
        for tab in (a, b):
            tab.js("compare()")
            codes.append(tab.wait("document.querySelector('#codes .code').textContent"))
            tab.shot("code")
            tab.js("document.getElementById('codes').close()")
        assert codes[0] == codes[1] and len(codes[0]) == 35, codes
        assert a.js("Secret.load().then(mine => mine.private.extractable)") is False
        print("They write to each other, encrypted, and see the same code", flush=True)

        a.click("Call", "#chat")
        b.wait("document.getElementById('calling').open")
        b.shot("ringing")
        b.click("Answer")
        for tab in (a, b):
            tab.wait("document.querySelectorAll('.tile').length === 2")
        a.js("call(state.friends.find(f => f.name === 'Cat').id)")
        cat.wait("ring")
        cat.do("answer", id=base.uuid("Ann"))
        keys = secret.CallKeys(circle)
        ear = Ear(test.port, cat.wait("media")["ticket"], keys)
        cat.do("call_ready", nonce=keys.nonce)
        keys.update(cat.wait("call", lambda m: len(m["members"]) == 3 and all(p["nonce"] for p in m["members"]))["members"], cat.do)
        for _ in range(2):
            keys.got(cat.wait("call_key"))
        a.js("document.getElementById('webcam').click()")
        b.js("document.getElementById('webcam').click()")
        lit = "[...document.querySelectorAll('.tile canvas:not([hidden])')].filter(c => c.getContext('2d').getImageData(0, 0, 320, 180).data.some((v, i) => i % 4 < 3 && v > 60)).length"
        for tab in (a, b):
            tab.wait(f"{lit} === 2")
            tab.wait("[...document.querySelectorAll('.tile')].some(t => t.innerText.includes('Cat') && t.classList.contains('loud'))")
        time.sleep(3)
        a.shot("call")
        for name in ("Ann", "Bob"):
            voice, pictures = (ear.got.get((base.uuid(name), kind), []) for kind in (calls.VOICE, calls.PICTURE))
            sound = array.array("h", b"".join(calls.decode(v) for v in voice))
            print(f"{name}: {len(voice)} pieces of sound, loudness {calls.loudness(sound):.0f}, {len(pictures)} pictures "
                  f"of {sum(map(len, pictures)) // max(1, len(pictures))} bytes", flush=True)  # fmt: skip
            assert voice and calls.loudness(sound) > 300 and len(pictures) > 20
            assert all(media.jpeg_size(p) == (320, 180) for p in pictures)
            assert all(len(v) == 323 for v in voice)
        # What a page plays, as the browser hears it: a tone of 440 Hz from the launcher
        a.js("""(async () => {
          const line_ = line, node = [...line_.speakers].find(([k]) => k.startsWith(state.friends.find(f => f.name === 'Cat').id))[1];
          const look = line_.context.createAnalyser(); look.fftSize = 8192; node.connect(look);
          await new Promise(r => setTimeout(r, 1000));
          const all = new Float32Array(look.frequencyBinCount); look.getFloatFrequencyData(all);
          window.pitch = all.indexOf(Math.max(...all)) * line_.context.sampleRate / look.fftSize; window.loud = Math.max(...all);
        })()""")
        pitch = a.js("window.pitch")
        print(f"Ann's browser plays {pitch:.0f} Hz at {a.js('window.loud'):.0f} dB", flush=True)
        assert abs(pitch - 440) < 12

        before = len(ear.got[base.uuid("Bob"), calls.PICTURE])
        b.click("Share screen")
        b.wait("line.shows === 'game'")
        b.click("Stop sharing")
        b.wait("line.shows === ''")
        assert len(ear.got[base.uuid("Bob"), calls.PICTURE]) > before
        print("Sharing a screen starts and stops", flush=True)

        a.js("document.getElementById('mic').click()")
        b.wait("[...document.querySelectorAll('.tile')].some(t => t.innerText.includes('Ann') && t.innerText.includes('Muted'))")
        a.size(390, 800)
        a.shot("call-phone")
        a.js("open('')")
        a.shot("dashboard-phone")
        a.size(1200, 760)
        ear.over = True
        a.js("document.getElementById('hangup').click()")
        a.wait("document.getElementById('call').hidden")
        b.wait("document.querySelectorAll('.tile').length === 2")
        cat.do("hangup")
        b.wait("document.getElementById('call').hidden")
        print("The call works in both directions, and ends", flush=True)

        a.do("Page.navigate", url=url)
        a.wait("document.getElementById('status')?.textContent === 'Online as Ann'")
        a.click("Make the party public")
        a.wait("[...document.querySelectorAll('button')].some(b => b.textContent === 'Join the voice chat')")
        a.click("Join the voice chat")
        a.wait("document.querySelectorAll('.tile').length === 1")  # alone, and it stays open
        a.shot("party-voice")
        a.click("Leave the voice chat")
        a.wait("document.getElementById('call').hidden")
        print("The voice chat of a party opens and closes", flush=True)
        a.click("Bob", "#people")
        a.wait("document.getElementById('log').innerText.includes('hi Ann')")
        a.click("Log out")
        a.wait("document.body.innerText.includes('Log in with Discord')")
        assert a.js("Object.keys(localStorage).length") == 0
        print("Still logged in after a reload, and logging out forgets the chats", flush=True)
        assert not chrome.problems, chrome.problems
    finally:
        chrome.close()
        test.tearDown()


if __name__ == "__main__":
    main()
