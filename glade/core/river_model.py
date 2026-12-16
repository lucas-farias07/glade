import RNS, LXMF
from glade.config import KEY_PATH
from pathlib import Path

from glade.core.basket_model import Basket, BasketState

class _Birdsong:
    """Announce handler: someone nearby said 'I'm here'."""
    aspect_filter = "lxmf.delivery"

    def __init__(self, callback):
        self.callback = callback

    def received_announce(self, destination_hash, announced_identity, app_data):
        self.callback(destination_hash.hex(), announced_identity.get_public_key())

class River:
    def __init__(self, identity, on_basket_arrival, on_basketstate_change, 
                on_birdsong_arrival, storage_path= Path(KEY_PATH / "lxmf")):
        self._identity = identity
        self._on_basket_arrival = on_basket_arrival
        self._on_basketstate_change = on_basketstate_change

        self._rns = RNS.Reticulum()
        self._router = LXMF.LXMRouter(storagepath=storage_path)
        self.me = self._router.register_delivery_identity(identity)
        self._router.register_delivery_callback(self._received)
        RNS.Transport.register_announce_handler(_Birdsong(on_birdsong_arrival))

        self.birdsong()

    def birdsong(self) -> None:
        self.me.announce()
    
    def send(self, contact_key: bytes, basket: Basket) -> str:
        contact = RNS.Identity(create_keys=False)
        contact.load_public_key(contact_key)
        dest = RNS.Destination(contact, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
        message = LXMF.LXMessage(dest, self.me, basket.msg, desired_method=LXMF.LXMessage.DIRECT)
        message.register_delivery_callback(lambda res: 
            self._on_basketstate_change(
                basket.id,
                BasketState.SENT
            )
        )

        message.register_failed_callback(lambda res:
            self._on_basketstate_change(
                basket.id,
                BasketState.TO_RETRY
            )
        )
        return ""