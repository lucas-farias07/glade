import sys
from getpass import getpass

from glade._mycel import account, contacts, payload, qr, settings
from glade._mycel import identity as ids
from glade._mycel.identity import fingerprint, user_id
from glade.core.text import printable
from glade.core.basket import BasketState
from glade.forest import network, view
from glade.forest.forager import Forager
from glade.store import StoreError

BANNER = """
    ===============================================
    #######  #        #######  #####    #######
    #        #        #     #  #    #   #
    #  ####  #        #######  #     #  #####
    #     #  #        #     #  #    #   #
    #######  #######  #     #  #####    #######
    ===============================================
"""

MENU = """\
=======================
| 1. Add friend       |
| 2. Text friend      |
| 3. Switch username  |
| 4. Exit             |
| 5. Network (RNS)    |
|                     |
| Ctrl+C/Ctrl+D exit  |
======================="""


def secret(prompt: str) -> str:
    # getpass reads the terminal, not a pipe. Piped input (tests) must still work.
    return getpass(prompt) if sys.stdin.isatty() else input(prompt)


def first_run() -> None:
    print("first time here, let's create your identity")
    username = input("(empty for device name) username-> ").strip()
    while True:
        pwd = secret("passphrase (empty = none)-> ")
        repeat = secret("repeat-> ") if pwd else ""
        try:
            warning = account.setup(username, pwd, repeat)
            break
        except account.StorageError as e:
            sys.exit(str(e))
        except ValueError as e:
            print(e)
    if warning:
        print(warning)


def log_in(username: str):
    print(f"<logging in as {printable(username)}>")
    hint = " (no passphrase set: just press Enter)" if ids.needs_passphrase() is False else ""
    while True:
        try:
            return account.login(secret(f"pwd{hint}-> "))
        except account.LoginError as e:
            print(e)
            if e.fatal:
                return None


def show_key(identity, username: str) -> None:
    art = qr.render(account.my_payload(identity, username))
    print("\nYour key (public key) ->\n", user_id(identity).hex())
    print("\nShow this QR code to a friend:")
    print(qr.ansi(art) if sys.stdout.isatty() else art)  # explicit black-on-white on a terminal


def add_friend() -> None:
    text = input("Friend's key or glade: link-> ")
    try:
        _, hint = payload.decode(text)
    except ValueError as e:
        print(e)
        return
    nickname = input(f"Nickname{f' [{printable(hint)}]' if hint else ''}-> ")
    try:
        print(f"Added {printable(account.add_friend(text, nickname))}")
    except ValueError as e:
        print(e)


NETWORK_MENU = """\
1. Turn RNS {rns}
2. Internet mode: node to connect to (a relay node, see docs/08-internet-mode.md)
3. Internet mode: host a node on this computer
4. Back"""


def network_settings() -> None:
    while True:
        print()
        print(network.status())
        print(NETWORK_MENU.format(rns="off" if settings.rns_enabled() else "on"))
        try:
            match input("-> ").strip():
                case "1":
                    settings.save(rns=not settings.rns_enabled())
                case "2":
                    text = input("host:port of the node (empty = none)-> ")
                    print(f"Node: {settings.set_node(text) or 'none'}")
                case "3":
                    on = settings.load()["listen"]
                    if on:
                        settings.set_listen(False)
                    else:
                        port = input(f"Port to listen on [{settings.load()['listen_port']}]-> ")
                        settings.set_listen(True, port)
                    print("Hosting is now " + ("off" if on else "on"))
                case "4":
                    return
                case _:
                    print("Choose 1-4.")
                    continue
        except ValueError as e:
            print(e)
            continue
        print("Takes effect the next time you start Glade.")


def pick_friend() -> tuple[str, str] | None:
    """Ask which friend to text. Returns (nickname, key hex) or None."""
    try:
        friends = list(contacts.load_contacts().values())
    except ValueError as e:
        print(e)
        return None
    if not friends:
        print("No friends yet. Add one first.")
        return None
    for i, c in enumerate(friends, 1):
        print(f"{i}. {printable(c['nickname'])}   {fingerprint(bytes.fromhex(c['key']))}")
    choice = input("Text which friend? (number, empty = cancel)-> ").strip()
    if not choice:
        return None
    if not choice.isdigit() or not 1 <= int(choice) <= len(friends):
        print(f"Choose 1-{len(friends)}.")
        return None
    c = friends[int(choice) - 1]
    return c["nickname"], c["key"]


def show(b, forager: Forager, nickname: str) -> None:
    who = "you" if view.mine(b, forager.me_hex) else printable(nickname)
    print(f"{who}: {printable(b.msg)}\n    {view.times(b, forager.me_hex)}")


def chat(forager: Forager, nickname: str, key_hex: str, now_chatting: dict) -> None:
    """Chat loop: type a line to send it, /back to leave. Messages from this friend
    are printed as they arrive (by the Forager's thread)."""
    key = bytes.fromhex(key_hex)
    print(f"\n--- chat with {printable(nickname)} ---")
    print(f"fingerprint: {fingerprint(key)}")
    print(f"Up to {forager.max_text_bytes} bytes per message. /back to leave, /history to reprint.")
    if not forager.transports:
        print(view.NO_NETWORK)
    for b in forager.history(key)[-20:]:
        show(b, forager, nickname)
    now_chatting["key"] = key_hex
    try:
        while True:
            line = input("you-> ")
            if line.strip() == "/back":
                return
            if line.strip() == "/history":
                for b in forager.history(key)[-20:]:
                    show(b, forager, nickname)
                continue
            try:
                b = forager.send(key, line)
            except ValueError as e:     # empty, or too long
                print(e)
                continue
            print(f"    {view.times(b, forager.me_hex)}")
    finally:
        now_chatting["key"] = None


def run(transports=None) -> None:
    """`transports(identity)` returns the transports to run (tests pass a fake one)."""
    if not account.has_identity():
        first_run()
    print(BANNER)

    username = account.read_username()
    identity = log_in(username)
    if identity is None:
        return
    try:
        forager = Forager(identity, username, (transports or network.default_transports)(identity))
    except StoreError as e:
        print(e)
        return
    now_chatting = {"key": None}

    def incoming(event: str, b) -> None:   # runs on the transport's thread
        if event == "updated" and b.state == BasketState.SENT and now_chatting["key"] == b.to_addr:
            # the line printed when the message was sent still says "pending": tell them it arrived
            print(f"\n    delivered: {printable(b.msg)[:40]}\nyou-> ", end="", flush=True)
        if event != "received":
            return
        try:
            names = {c["key"]: c["nickname"] for c in contacts.load_contacts().values()}
        except ValueError:   # damaged file: show the sender as unknown rather than lose the message notice
            names = {}
        who = names.get(b.from_addr) or f"unknown {fingerprint(bytes.fromhex(b.from_addr))[:9]}"
        if now_chatting["key"] == b.from_addr:
            print(f"\n{printable(who)}: {printable(b.msg)}\n    {view.times(b, forager.me_hex)}\nyou-> ",
                  end="", flush=True)
        else:
            print(f"\n<new message from {printable(who)}>", flush=True)

    forager.subscribe(incoming)
    forager.start()
    try:
        for problem in forager.problems:
            print(f"<{problem}>")
        print("\n<Log-in successful>")
        show_key(forager.identity, username)

        while True:
            print()
            print(MENU)
            match input("-> ").strip():
                case "1":
                    add_friend()
                case "2":
                    friend = pick_friend()
                    if friend:
                        chat(forager, *friend, now_chatting)
                case "3":
                    new = input("New username (empty = cancel)-> ").strip()
                    if new:
                        forager.name = account.save_username(new)
                        print(f"Username is now {forager.name}")
                case "4":
                    return
                case "5":
                    network_settings()
                case _:
                    print("Choose 1-5.")
    finally:
        forager.stop()
        forager.store.close()


def main() -> None:
    try:
        run()
    except (KeyboardInterrupt, EOFError):  # Ctrl+C / Ctrl+D
        print()


if __name__ == "__main__":
    main()
