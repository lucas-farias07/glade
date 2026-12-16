from textual.content import Content, Span
from textual.markup import MarkupError
from textual.style import Style


def is_markup(nick: str) -> bool:
    try:
        Content.from_markup(nick)
    except MarkupError:
        return False
    return True


def plain(text: str) -> Content:
    """Text that is shown exactly as typed: no markup. For anything a person typed that is not
    a nickname (username, an error that repeats their input). `[/]` in a Label would crash."""
    return Content(text)


def render(nick: str) -> Content:
    """A nickname for display. [red]bob keeps its colour, but links and click actions are
    dropped: a nickname can come from someone else's QR code, and `[@click=app.quit]` would
    run an app action when it is clicked. A broken tag shows as plain text, never a crash."""
    if not is_markup(nick):
        return Content(nick)
    content = Content.from_markup(nick)
    safe = []
    for span in content.spans:
        style = Style.parse(span.style) if isinstance(span.style, str) else span.style
        if not (getattr(style, "link", None) or getattr(style, "meta", None)):
            safe.append(span)
    return Content(content.plain, spans=safe)
