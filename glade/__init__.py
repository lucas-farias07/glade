import logging

# Glade has no log file yet. Without a handler Python prints every logged error, with its whole
# traceback, on stderr: that wrecked the CLI screen when a network failed to start (the user
# already gets a one-line message from the Forager).
logging.getLogger("glade").addHandler(logging.NullHandler())
