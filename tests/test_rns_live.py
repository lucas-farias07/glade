"""Real RNS, real processes, one machine. Each Glade node is its own process (RNS can
start once per process) with its own GLADE_HOME, started through tests/live_node.py.

This proves the code works on localhost. It does NOT prove anything about real networks
(NAT, firewalls, latency, other people's Wi-Fi): those are tested by hand, see
docs/08-internet-mode.md.
"""
import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = 10.0   # seconds, the delay target from docs/03-messages.md
LAST_DELAYS: dict[str, float] = {}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Node:
    """A running tests/live_node.py. `home` can be reused to restart the same user."""

    def __init__(self, test, cfg, home=None):
        self.home = home or tempfile.mkdtemp(prefix="glade-live-")
        self.p = subprocess.Popen(
            [sys.executable, str(ROOT / "tests" / "live_node.py"), json.dumps(cfg)], cwd=ROOT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            env={**os.environ, "GLADE_HOME": self.home})
        test.addCleanup(self.kill)
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=lambda: [self.lines.put(l.rstrip()) for l in self.p.stdout],
                         daemon=True).start()
        self.log: list[str] = []
        self.key = bytes.fromhex(self.wait("READY", 30).split()[1])

    def wait(self, prefix, timeout=TARGET):
        end = time.time() + timeout
        while time.time() < end:
            try:
                line = self.lines.get(timeout=0.1)
            except queue.Empty:
                continue
            self.log.append(line)
            if line.startswith(prefix):
                return line
        raise AssertionError(f"no '{prefix}' within {timeout}s, got: {self.log[-8:]}")

    def send(self, to, text):
        t0 = time.time()
        self.p.stdin.write(f"send {to.key.hex()} {text}\n")
        self.p.stdin.flush()
        self.wait("RESULT")
        return t0

    def delay(self, t0, text):
        """Seconds from `t0` until this node showed `text` (both processes share our clock)."""
        line = self.wait("EVENT received")
        assert line.endswith(text), line
        return int(line.split()[2]) / 1000 - t0

    def kill(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()
        for f in (self.p.stdin, self.p.stdout):
            f.close()

    def quit(self):
        self.p.stdin.write("quit\n")
        self.p.stdin.flush()
        self.p.wait(timeout=20)


@unittest.skipIf(os.environ.get("GLADE_SKIP_LIVE"), "GLADE_SKIP_LIVE is set")
class LiveTest(unittest.TestCase):
    def both_ways(self, a, b, settle=3.0):
        time.sleep(settle)   # let the nodes connect and hear each other's announce
        for src, dst, name in ((a, b, "A->B"), (b, a, "B->A")):
            text = f"hello {name}"
            t0 = src.send(dst, text)
            d = dst.delay(t0, text)
            src.wait("EVENT updated SENT")
            self.assertLess(d, TARGET, name)
            LAST_DELAYS[f"{self._testMethodName} {name}"] = d

    def test_tcp_server_and_client_over_localhost(self):
        port = free_port()
        a = Node(self, {"local": False, "listen": True, "listen_port": port})
        b = Node(self, {"local": False, "node": f"127.0.0.1:{port}"})
        self.both_ways(a, b)

    def test_through_a_separate_rnsd_node(self):
        port = free_port()
        conf = Path(tempfile.mkdtemp(prefix="glade-rnsd-"))
        (conf / "config").write_text(f"""\
[reticulum]
  enable_transport = Yes
  share_instance = No
  instance_name = rnsdtest
[logging]
  loglevel = 2
[interfaces]
  [[Shared node]]
    type = TCPServerInterface
    enabled = yes
    listen_ip = 127.0.0.1
    listen_port = {port}
""")
        rnsd = subprocess.Popen([str(Path(sys.executable).parent / "rnsd"), "--config", str(conf)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: (rnsd.kill(), rnsd.wait(), rnsd.stdout.close()))
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.3)
        else:
            self.fail("rnsd did not start listening")
        a = Node(self, {"local": False, "node": f"127.0.0.1:{port}"})
        b = Node(self, {"local": False, "node": f"127.0.0.1:{port}"})
        self.both_ways(a, b, settle=4.0)

    def test_message_to_an_offline_friend_arrives_when_they_come_back(self):
        port = free_port()
        a = Node(self, {"local": False, "listen": True, "listen_port": port})
        cfg_b = {"local": False, "node": f"127.0.0.1:{port}"}
        b = Node(self, cfg_b)
        time.sleep(3)
        b.quit()                                           # b goes offline
        a.send(b, "are you there")                         # nobody to receive it
        a.wait("EVENT updated TO_RETRY", 15)               # stays pending, not lost
        b2 = Node(self, cfg_b, home=b.home)                # same user comes back
        self.assertEqual(b2.key, b.key)
        b2.wait("EVENT received", 20)                      # announce -> immediate retry
        a.wait("EVENT updated SENT", 10)


def tearDownModule():
    for name, seconds in LAST_DELAYS.items():
        print(f"live delay {name}: {seconds * 1000:.0f} ms", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
