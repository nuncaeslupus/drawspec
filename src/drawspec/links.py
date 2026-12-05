"""Which `link` values a drawing may carry: one rule, read by the schema and the emitter.

A link is written into the SVG as an `<a href>`, and a reader clicks it. So only
what goes somewhere is allowed: an `http://` or `https://` address, a path
relative to the page, or a `#fragment` on it. Any other scheme can run or carry
something — `javascript:`, `data:` — or hand the click to another program, such
as `mailto:`, and is refused.
"""

from __future__ import annotations

import re
from typing import Final

#: A scheme as a URL parser reads one: a letter, then letters, digits, `+`, `-`
#: or `.`, up to the first colon, before any `/`, `?` or `#`.
_SCHEME: Final = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")

#: The schemes a link may name.
SCHEMES: Final = ("http", "https")


def link_refusal(link: str) -> str:
    """Why `link` may not be drawn, or the empty string when it may.

    Whitespace, control characters and backslashes are refused outright: a
    browser drops a tab or newline from inside a URL and reads a backslash as a
    slash, so `java\\nscript:` and `\\\\host` would not mean what they look like.
    """
    if not link:
        return "a link is a URL: an empty one goes nowhere. Drop the field."
    if any(ord(character) <= 0x20 or ord(character) == 0x7F for character in link):
        return (
            f"{link!r} contains a space or a control character. Percent-encode it "
            f"(%20 for a space)."
        )
    if "\\" in link:
        return f"{link!r} contains a backslash, which a browser reads as a slash. Write '/'."
    scheme = _SCHEME.match(link)
    if scheme is not None:
        name = scheme.group(0)[:-1].lower()
        if name not in SCHEMES:
            return (
                f"a link may be an http:// or https:// address, a relative path or a "
                f"#fragment; {name + ':'!r} is none of those, and a click on it could run "
                f"or open something other than a page. Link to a page instead."
            )
        if not link[scheme.end() :].startswith("//") or len(link) == scheme.end() + 2:
            return f"{link!r} names no host: write it as {name}://host/path."
        return ""
    if link.startswith("//"):
        return f"{link!r} leaves out its scheme: write https:{link}."
    return ""


__all__ = ["SCHEMES", "link_refusal"]
