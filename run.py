import sys
from getpass import getpass

from glade._mycel import account, payload, qr
from glade._mycel.identity import user_id
from glade.forest.forager import Forager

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
        except ValueError as e:
            print(e)
    if warning:
        print(warning)


def log_in(username: str):
    print(f"<logging in as {username}>")
    while True:
        try:
            return account.login(secret("pwd-> "))
        except account.LoginError as e:
            print(e)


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
    nickname = input(f"Nickname{f' [{hint}]' if hint else ''}-> ")
    try:
        print(f"Added {account.add_friend(text, nickname)}")
    except ValueError as e:
        print(e)


def run() -> None:
    if not account.has_identity():
        first_run()
    print(BANNER)

    username = account.read_username()
    forager = Forager(log_in(username), username)
    print("\n<Log-in successful>")
    show_key(forager.identity, username)

    while True:
        print()
        print(MENU)
        match input("-> ").strip():
            case "1":
                add_friend()
            case "2":
                print("Not implemented yet.")
            case "3":
                new = input("New username (empty = cancel)-> ").strip()
                if new:
                    forager.name = account.save_username(new)
                    print(f"Username is now {forager.name}")
            case "4":
                return
            case _:
                print("Choose 1-4.")


def main() -> None:
    try:
        run()
    except (KeyboardInterrupt, EOFError):  # Ctrl+C / Ctrl+D
        print()


if __name__ == "__main__":
    main()
