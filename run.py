from glade.core.forager_model import Forager
from glade.config import KEY_PATH
from glade._mycel.identity import IDENTITY_FILE, create_identity
from getpass import getuser, getpass
import json

PROFILE = KEY_PATH / "profile.json"

def main_menu() -> None:
    print("=======================")
    print("| 1. Add friend       |")
    print("| 2. Text friend      |")
    print("| 3. Switch username  |")
    print("|                     |")
    print("| -> Ctrl+c to exit   |")
    print("=======================")

def main() -> None:
    if not IDENTITY_FILE.exists():
        print("first time here, let's create your identity")
        username = ""
        username = input("(empty for device name) username-> ").strip()
        if username == "":
            username = getuser()


        while True:
            pwd = getpass("passphrase (empty = none)-> ")
            if pwd == "":
                pwd = None
                print("no passphrase: anyone who copies your key file can act as you")
            else:
                if len(pwd) < 8:
                    print("short passphrase: protects against casual access, "
                        "not against someone who copies your file")
                if getpass("repeat-> ") != pwd:
                    print("they don't match, try again")
                    continue
            try:
                create_identity(pwd)
                break
            except ValueError as e:      # shorter than the minimum length
                print(e)

        PROFILE.write_text(json.dumps({"username": username}))

    print("""
    ===============================================
    #######  #        #######  #####    #######
    #        #        #     #  #    #   #
    #  ####  #        #######  #     #  #####
    #     #  #        #     #  #    #   #
    #######  #######  #     #  #####    #######
    ===============================================
    """)

    username = json.loads(PROFILE.read_text())["username"]
    print(f"<logging in as {username}>")
    logged = False

    while not logged:
        pwd_in = getpass("pwd-> ")
        try:
            lucas = Forager(None, None, name=username, pwd=pwd_in)
            logged = True
        except ValueError as e:
            print("Password incorrect or error in decrypting.")

    print()
    print("<Log-in successful")
    print()
    print("Your key(public key) ->\n", lucas.identity.get_public_key().hex())
    main_menu()
    input("-> ")
    if input == "1":
        print()
        new_friend_key = input("Friend's key:")
        

if __name__ == "__main__":
    main()