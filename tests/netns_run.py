"""Run inside `unshare -Urn` by test_rns_live.NetnsTest (not a unittest).

Builds two network namespaces joined by a veth pair, starts one real Glade node in each
with the default settings (RNS AutoInterface only), sends a message each way right after
both started, and prints `DELAY A->B <seconds>` and `DELAY B->A <seconds>`.
"""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_rns_live import Node  # noqa: E402


class Cleanups:
    def __init__(self):
        self.fns = []

    def addCleanup(self, fn):
        self.fns.append(fn)

    def run(self):
        for fn in reversed(self.fns):
            fn()


def ip(*args, ns=()):
    subprocess.run([*ns, "ip", *args], check=True)


def main() -> None:
    cleanup = Cleanups()
    other = subprocess.Popen(["unshare", "-n", "sleep", "600"])   # the second "laptop"
    try:
        time.sleep(0.5)
        theirs = ["nsenter", "-t", str(other.pid), "-n"]
        ip("link", "set", "lo", "up")
        ip("link", "add", "v0", "type", "veth", "peer", "name", "v1")
        ip("link", "set", "v1", "netns", str(other.pid))
        ip("link", "set", "v0", "up")
        ip("link", "set", "lo", "up", ns=theirs)
        ip("link", "set", "v1", "up", ns=theirs)
        time.sleep(4)   # IPv6 link-local addresses need a moment
        a = Node(cleanup, {})
        b = Node(cleanup, {}, prefix=theirs)
        for src, dst, name in ((a, b, "A->B"), (b, a, "B->A")):
            t0 = src.send(dst, f"hello {name}")
            line = dst.wait("EVENT received", 30)
            print("DELAY", name, int(line.split()[2]) / 1000 - t0, flush=True)
            src.wait("EVENT updated SENT", 30)
    finally:
        cleanup.run()
        other.kill()


if __name__ == "__main__":
    main()
