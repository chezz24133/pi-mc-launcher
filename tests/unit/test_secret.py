"""Encryption in the launcher, and whether the game and the website understand it. The last two need a JDK and Node."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from pi_mc_launcher.social import secret  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ANN, BOB, CAT = "a" * 32, "b" * 32, "c" * 32
WORDS = "Grüße aus der Höhle \U0001f48e"

JAVA = """package dev.piclient;
import java.util.*;
public class Try {
    public static void main(String[] args) throws Exception {
        Scanner in = new Scanner(System.in, "UTF-8");
        java.io.PrintStream out = new java.io.PrintStream(System.out, true, "UTF-8");
        Secret mine = Secret.load(java.nio.file.Path.of(args[0]));
        out.println(mine.key);
        String[] w = in.nextLine().split(" ");
        Secret.Box box = new Secret.Box();
        box.v = 1; box.p = w[0]; box.e = w[1]; box.c = w[2]; box.k = Map.of(w[3], w[4]);
        out.println(new String(mine.unlock(box, "say|ann|bob"), "UTF-8"));
        Secret.Box back = mine.lock(Secret.utf8(in.nextLine()), "say|bob|ann", List.of(w[0], mine.key));
        out.println(back.p + " " + back.e + " " + back.c + " " + Secret.id(w[0]) + " " + back.k.get(Secret.id(w[0])));
        out.println(Secret.code("bob", List.of(mine.key), "ann", List.of(w[0])));
        byte[] key = HexFormat.of().parseHex(in.nextLine());
        byte[] packet = HexFormat.of().parseHex(in.nextLine());
        Secret.Stream theirs = new Secret.Stream(packet[1], key);
        byte[] rest = Arrays.copyOfRange(packet, 1, packet.length);
        out.println(new String(theirs.unlock("a".repeat(32), packet[0], rest), "UTF-8") + " " + theirs.unlock("a".repeat(32), packet[0], rest));
        out.println(HexFormat.of().formatHex(new Secret.Stream(7, key).lock("b".repeat(32), 2, Secret.utf8("picture"))));
    }
}
"""
NODE = """
const fs = require("fs"), rl = require("readline").createInterface({ input: process.stdin }), lines = rl[Symbol.asyncIterator]();
const next = async () => (await lines.next()).value;
globalThis.localStorage = {};
const Secret = (0, eval)(fs.readFileSync(process.argv[2], "utf8") + ";Secret");
(async () => {
  const mine = await Secret.make(), hex = (d) => Buffer.from(d).toString("hex");
  console.log(mine.key);
  const w = (await next()).split(" ");
  const box = { v: 1, p: w[0], e: w[1], c: w[2], k: { [w[3]]: w[4] } };
  console.log(Buffer.from(await Secret.unlock(mine, box, "say|ann|bob")).toString());
  const back = await Secret.lock(mine, Buffer.from(await next()), "say|bob|ann", [w[0], mine.key]);
  const id = Object.keys(back.k).find((k) => k === process.argv[3]);
  console.log([back.p, back.e, back.c, id, back.k[id]].join(" "));
  console.log(await Secret.code("bob", [mine.key], "ann", [w[0]]));
  const key = Buffer.from(await next(), "hex"), packet = Uint8Array.from(Buffer.from(await next(), "hex"));
  const circle = new Secret.Circle(mine); circle.me = "b".repeat(32);
  const call = new Secret.CallKeys(circle); call.state = "on";
  const use = (u) => crypto.subtle.importKey("raw", key, "AES-GCM", false, [u]);
  call.theirs["a".repeat(32)] = new Map([[packet[1], { key: await use("decrypt"), last: -1 }]]);
  const got = await call.unlock("a".repeat(32), packet[0], packet.subarray(1));
  console.log(Buffer.from(got.data).toString() + " " + await call.unlock("a".repeat(32), packet[0], packet.subarray(1)));
  call.mine = [{ number: 7, key: await use("encrypt"), from: 0 }];
  console.log(hex(await call.lock(2, Buffer.from("picture"))));
  process.exit(0);
})();
"""


@unittest.skipUnless(secret.POSSIBLE, "needs the Python package cryptography")
class TestSecret(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def circles(self, *names: str) -> dict:
        all_ = {n: secret.Circle(secret.Device.new()) for n in names}
        for name, circle in all_.items():
            circle.me, circle.party = name, list(names)
            circle.told({n: [c.device.key] for n, c in all_.items()})
        return all_

    def test_only_for_who_it_is(self) -> None:
        ann, bob, cat = (secret.Device.new() for _ in range(3))
        box = json.loads(json.dumps(ann.lock(b"hello", "say|a|b", [bob.key])))
        self.assertEqual(bob.unlock(box, "say|a|b"), b"hello")
        for device, changed, about in (
            (cat, box, "say|a|b"),
            (bob, box, "say|a|party"),
            (bob, {**box, "p": cat.key}, "say|a|b"),
            (bob, {**box, "c": box["c"][:-8] + "AAAAAAA="}, "say|a|b"),
            (bob, {**box, "e": secret._text(b"\4" + bytes(64))}, "say|a|b"),
            (bob, {**box, "k": None}, "say|a|b"),
            (bob, "nonsense", "say|a|b"),
        ):
            with self.assertRaises(secret.Unreadable):
                device.unlock(changed, about)
        # Someone in a party can read a message, but not put other words into the mouth of its sender
        party = ann.lock(b"hello", "say|a|party", [bob.key, cat.key])
        fake = {**cat.lock(b"lies", "say|a|party", [bob.key]), "k": party["k"], "p": ann.key}
        with self.assertRaises(secret.Unreadable):
            bob.unlock(fake, "say|a|party")

    def test_file(self) -> None:
        path = self.folder / "new" / "key"
        device = secret.Device.load(path)
        self.assertEqual(secret.Device.load(path).key, device.key)
        self.assertEqual(path.read_text().split()[1], device.key)
        self.assertEqual(path.stat().st_mode & 0o077 if secret.os.name == "posix" else 0, 0)
        path.write_text("broken")
        self.assertNotEqual(secret.Device.load(path).key, device.key)

    def test_without_the_old_part_of_openssl(self) -> None:
        code = "from pi_mc_launcher.social import secret; print(secret.POSSIBLE, len(secret.Device.new().id))"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "OPENSSL_MODULES": str(self.folder)}
        done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
        self.assertEqual(done.stdout.split(), ["True", "16"], done.stderr)

    def test_messages(self) -> None:
        all_ = self.circles(ANN, BOB, CAT)
        sent = {"from": ANN, "to": "party", "name": "Ann", "at": 5, **all_[ANN].say("party", WORDS)}
        self.assertNotIn("text", sent)
        for who in (ANN, BOB, CAT):
            got, new = all_[who].read(sent)
            self.assertEqual((got["text"], got["safe"], new), (WORDS, True, False))
        with self.assertRaises(secret.Unreadable):
            all_[BOB].read(sent)  # the server sends it again
        private = {"from": ANN, "to": BOB, **all_[ANN].say(BOB, "hi \u202e\u00a7cthere")}
        self.assertEqual(all_[BOB].read(private)[0]["text"], "hi cthere")
        self.assertTrue(all_[CAT].read(private)[0]["broken"])
        self.assertTrue(all_[BOB].read({"from": ANN, "to": BOB, "text": "from the server"})[0]["odd"])
        self.assertEqual(all_[ANN].code(BOB), all_[BOB].code(ANN))
        self.assertNotEqual(all_[ANN].code(BOB), all_[ANN].code(CAT))

    def test_what_the_server_says(self) -> None:
        path = self.folder / "known"
        ann = secret.Circle(secret.Device.new(), path)
        ann.me, bob = ANN, secret.Device.new()
        self.assertEqual(ann.say(BOB, "hi"), {"text": "hi"}, "he has an old version")
        self.assertFalse(ann.safe(BOB))
        self.assertEqual(ann.told({BOB: [bob.key, "nonsense"]}), [], "the first one is no news")
        self.assertEqual(ann.now[BOB], [bob.key])
        again = secret.Circle(ann.device, path)
        again.me = ANN
        again.told({BOB: []})
        self.assertIn("box", again.say(BOB, "hi"), "the server can't switch it off")
        self.assertEqual(again.told({BOB: [bob.key, secret.Device.new().key]}), [BOB], "nor add a device quietly")

    def test_call(self) -> None:
        all_ = self.circles(ANN, BOB)
        ann, bob = (secret.CallKeys(all_[n]) for n in (ANN, BOB))
        sent: list = []
        members = [{"id": n, "name": n, "key": all_[n].device.key, "nonce": c.nonce} for n, c in ((ANN, ann), (BOB, bob))]
        ann.update([members[0]], lambda *a, **k: sent.append(k))
        self.assertIsNone(ann.lock(1, b"x"), "nobody is there")
        ann.update([members[0], {**members[1], "nonce": ""}], lambda *a, **k: sent.append(k))
        self.assertIsNone(ann.lock(1, b"x"), "he is not ready")
        ann.update(members, lambda *a, **k: sent.append(k))
        bob.update(members, lambda *a, **k: None)
        self.assertEqual([s["id"] for s in sent], [BOB])
        packet = ann.lock(1, b"voice")
        self.assertNotIn(b"voice", packet)
        self.assertIsNone(bob.unlock(ANN, packet[0], packet[1:]), "without her key")
        bob.got({"from": ANN, "box": sent[0]["box"]})
        self.assertEqual(bob.unlock(ANN, packet[0], packet[1:]), (1, b"voice"))
        self.assertIsNone(bob.unlock(ANN, packet[0], packet[1:]), "twice")
        packet = ann.lock(2, b"picture")
        self.assertIsNone(bob.unlock(ANN, 17, packet[1:]), "as another kind")
        self.assertIsNone(bob.unlock(ANN, 1, b"from the server"), "not encrypted")
        later = secret.CallKeys(all_[BOB])
        later.update(members, lambda *a, **k: None)
        later.got({"from": ANN, "box": sent[0]["box"]})
        self.assertEqual(later._theirs, {}, "a key of an old call")
        # He leaves and comes back: a new key, and never the same number twice with one key
        ann.update(members[:1], lambda *a, **k: None)
        ann.update([members[0], {**members[1], "nonce": "0" * 32}], lambda *a, **k: sent.append(k))
        self.assertEqual(len(sent), 2)
        old = ann.lock(1, b"x")
        ann._mine[1] = (*ann._mine[1][:2], 0.0)
        new = ann.lock(1, b"x")
        self.assertNotEqual(old[1], new[1])

    def test_call_with_old_versions(self) -> None:
        all_ = self.circles(ANN, BOB)
        call = secret.CallKeys(all_[ANN])
        call.update([{"id": ANN}, {"id": CAT, "name": "Cat"}], lambda *a, **k: None)
        self.assertEqual((call.state, call.lock(1, b"x")), ("off", b"\1x"))
        self.assertEqual(call.unlock(CAT, 1, b"y"), (1, b"y"))
        call.update([{"id": ANN}, {"id": BOB, "name": "Bob"}], lambda *a, **k: None)
        self.assertEqual((call.state, call.lock(1, b"x")), ("blocked", None), "he had a key before")

    def _understands(self, command: list) -> None:
        mine = secret.Device.new()
        other = subprocess.Popen([*map(str, command), mine.id], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.addCleanup(lambda: (other.kill(), other.wait(), other.stdin.close(), other.stdout.close()))

        def say(line: str) -> None:
            other.stdin.write(line + "\n")
            other.stdin.flush()

        def hear() -> str:
            return other.stdout.readline().strip()

        key = hear()
        box = mine.lock(WORDS.encode(), "say|ann|bob", [key])
        say(" ".join((box["p"], box["e"], box["c"], *next(iter(box["k"].items())))))
        self.assertEqual(hear(), WORDS)
        say(WORDS)
        p, e, c, i, k = hear().split()
        self.assertEqual(p, key)
        self.assertEqual(mine.unlock({"v": 1, "p": p, "e": e, "c": c, "k": {i: k}}, "say|bob|ann").decode(), WORDS)
        self.assertEqual(hear(), secret.code("ann", [mine.key], "bob", [key]))
        circle = secret.Circle(mine)
        circle.me = ANN
        call = secret.CallKeys(circle)
        call.state, call._mine = "on", [(7, b"k" * 32, 0.0)]
        say((b"k" * 32).hex())
        say(call.lock(1, b"voice").hex())
        self.assertEqual(hear(), "voice null")
        call._theirs[BOB] = {7: [secret.AESGCM(b"k" * 32), -1]}
        packet = bytes.fromhex(hear())
        self.assertEqual(call.unlock(BOB, packet[0], packet[1:]), (2, b"picture"))

    def test_the_game_understands(self) -> None:
        if not shutil.which("javac"):
            self.skipTest("needs a JDK")
        package = self.folder / "dev/piclient"
        package.mkdir(parents=True)
        shutil.copy(ROOT / "client/src/dev/piclient/Secret.java", package)
        (package / "Try.java").write_text(JAVA)
        subprocess.run(["javac", "-d", self.folder, *package.glob("*.java")], check=True)
        key = self.folder / "key"
        for _ in range(2):  # its own new key, then the same one again
            self._understands(["java", "-cp", self.folder, "dev.piclient.Try", key])
        secret.Device.load(key)
        self.assertEqual(secret.Device.load(key).key, key.read_text().split()[1], "the launcher reads the key of the game")

    def test_the_website_understands(self) -> None:
        if not shutil.which("node"):
            self.skipTest("needs Node")
        script = self.folder / "try.js"
        script.write_text(NODE)
        self._understands(["node", script, ROOT / "server/web/secret.js"])


if __name__ == "__main__":
    unittest.main()
