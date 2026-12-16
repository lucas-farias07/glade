import RNS, LXMF, getpass
from glade._mycel.identity import create_identity, load_identity

class Forager:
    def __init__(self, on_msg, peer, name=getpass.getuser(), pwd=None) -> None:
        self.identity = load_identity(pwd)
        self.rns = RNS.Reticulum()
        self.name = name
    

