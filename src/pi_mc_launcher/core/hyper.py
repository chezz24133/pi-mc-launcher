"""The part of Hyper Drive that runs as root, for one game. priority.py starts it with pkexec, which asks for the password.

It takes the processor to full speed and puts the game's threads first. No overclocking, and no real-time scheduling,
which could freeze the whole computer. Everything is put back when the game ends or the launcher closes the pipe.
Only this file runs as root, so it uses nothing else of the launcher.
"""

import json
import os
import select
import signal
import sys
import time

FIRST = ("Render thread", "Server thread")
FIRST_NICE, OTHER_NICE = -20, -5
KEEP_ALIVE = -300  # oom_score_adj: if memory runs out, something else goes first
EVERY = 3  # seconds


def read(path):
    with open(path) as file:
        return file.read().strip()


def write(path, text):
    with open(path, "w") as file:
        file.write(text)


class Hyper:
    def __init__(self, pid, user, proc="/proc", system="/sys", latency="/dev/cpu_dma_latency"):
        self.folder, self.system, self.latency = f"{proc}/{pid}", system, latency
        self.before = {}  # file: what was in it
        self.held = None
        self.started = self.birth()
        if self.started is None or os.stat(self.folder).st_uid != user:
            raise SystemExit("That is not a program of yours.")

    def birth(self):
        """When the game started, so that another program with its number is never mistaken for it. None: it ended."""
        try:
            after_name = read(self.folder + "/stat").rpartition(")")[2].split()
            return None if after_name[0] == "Z" else after_name[19]
        except (OSError, IndexError):
            return None

    def alive(self):
        return self.birth() == self.started

    def change(self, path, text):
        try:
            old = read(path)
            if old != text:
                write(path, text)
                self.before.setdefault(path, old)
            return True
        except OSError:
            return False

    def governors(self):
        """Of the processor, and of graphics chips that have one."""
        found = []
        for folder, kind in (("devices/system/cpu/cpufreq", "scaling_"), ("class/devfreq", "")):
            try:
                names = os.listdir(f"{self.system}/{folder}")
            except OSError:
                continue
            for name in sorted(names):
                where = f"{self.system}/{folder}/{name}/{kind}"
                try:
                    if "performance" in read(where + "available_governors").split():
                        found.append(where + "governor")
                except OSError:
                    pass
        return found

    def on(self):
        done = {"fast": any([self.change(g, "performance") for g in self.governors()])}
        try:
            self.held = open(self.latency, "wb", buffering=0)  # as long as it is open, the processor doesn't doze off
            self.held.write(b"\0\0\0\0")
        except OSError:
            pass
        done["kept"] = self.change(self.folder + "/oom_score_adj", str(KEEP_ALIVE))
        done["first"] = self.threads()
        return done

    def threads(self, back=False):
        """New ones appear all the time."""
        reached = False
        try:
            tasks = os.listdir(self.folder + "/task")
        except OSError:
            return False
        for task in tasks:
            try:
                first = read(f"{self.folder}/task/{task}/comm") in FIRST
                goal = 0 if back else FIRST_NICE if first else OTHER_NICE
                if os.getpriority(os.PRIO_PROCESS, int(task)) != goal:
                    os.setpriority(os.PRIO_PROCESS, int(task), goal)
                reached = reached or first
            except OSError:
                pass
        return reached

    def off(self):
        if self.held:
            self.held.close()
        same = self.alive()
        for path, old in self.before.items():
            if same or not path.startswith(self.folder):
                try:
                    write(path, old)
                except OSError:
                    pass
        self.before = {}
        if same:
            self.threads(back=True)


def main(pid, user, pipe=0):
    def _end(*_args):
        raise SystemExit(0)

    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, _end)
    hyper = Hyper(pid, user)
    try:
        print(json.dumps(hyper.on()), flush=True)
        while hyper.alive():
            if select.select([pipe], [], [], EVERY)[0] and not os.read(pipe, 100):
                break  # the launcher switched it off, or is gone
            hyper.threads()
    finally:
        hyper.off()


if __name__ == "__main__":
    main(int(sys.argv[1]), int(os.environ.get("PKEXEC_UID") or os.environ["SUDO_UID"]))
