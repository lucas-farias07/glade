class Forager:
    """Glue between identity, store and Rivers. For now it only holds the identity;
    sending and receiving arrive with M1."""

    def __init__(self, identity, name) -> None:
        self.identity = identity
        self.name = name
