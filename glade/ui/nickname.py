from textual.content import Content
from textual.markup import MarkupError


def is_markup(nick: str) -> bool:
    try:
        Content.from_markup(nick)
    except MarkupError:
        return False
    return True


def render(nick: str) -> Content:
    # [red]bob works. broken tag -> plain text, no crash.
    return Content.from_markup(nick) if is_markup(nick) else Content(nick)
