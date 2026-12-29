from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    return str(Path(home) / "bin" / name) if home else shutil.which(name) or ""


def jdk() -> int:
    try:
        said = subprocess.run([tool("javac"), "-version"], capture_output=True, text=True).stdout
        return int(said.split()[1].split(".")[0])
    except (OSError, IndexError, ValueError):
        return 0


@unittest.skipUnless(jdk() >= 21, "needs a JDK, at least Java 21")
class Codecs(unittest.TestCase):
    def test_sound_and_pictures_of_a_call(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            sources = [ROOT / f"client/src/dev/piclient/{name}.java" for name in ("Adpcm", "Jpeg")]
            sources.append(ROOT / "tests/java/dev/piclient/CodecCheck.java")
            subprocess.run([tool("javac"), "-d", out, *map(str, sources)], check=True)
            run = subprocess.run([tool("java"), "-cp", out, "dev.piclient.CodecCheck"], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
