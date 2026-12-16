"""One real Glade node for the live tests (not a unittest): a Forager on a real RNS
transport, driven through stdin/stdout. Run it with GLADE_HOME set to its own folder.

    python tests/live_node.py '<settings json>'

stdout lines:   READY <key hex>
                EVENT received <ms> <text>        (ms = this machine's clock when it arrived)
                EVENT updated <state> <ms> <text>
                RESULT <what>
stdin commands: send <key hex> <text> | state | quit
"""
import json
import os
import sys
import time
from pathlib import Path

if not os.environ.get("GLADE_HOME"):   # never touch (or announce) a real identity by accident
    sys.exit("live_node.py needs GLADE_HOME set to a throwaway folder")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from glade._mycel import account, identity, settings  # noqa: E402
from glade.forest import network  # noqa: E402
from glade.forest.forager import Forager  # noqa: E402


def out(*parts) -> None:
    print(*parts, flush=True)


def main() -> None:
    settings.save(**json.loads(sys.argv[1]))
    if not account.has_identity():
        account.setup("live", "", "")
    ident = account.login("")
    f = Forager(ident, "live", network.default_transports(ident))
    f.subscribe(lambda ev, b: out("EVENT", ev if ev == "received" else f"updated {b.state.name}",
                                  int(time.time() * 1000), b.msg))
    f.start()   # main thread: RNS installs signal handlers
    out("READY", identity.user_id(ident).hex(), *f.problems)
    for line in sys.stdin:
        cmd, _, rest = line.rstrip("\n").partition(" ")
        if cmd == "send":
            key, _, text = rest.partition(" ")
            out("RESULT sent", f.send(bytes.fromhex(key), text).state.name, int(time.time() * 1000))
        elif cmd == "quit":
            break
    f.stop()
    f.store.close()


if __name__ == "__main__":
    main()
