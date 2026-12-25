"""A time limit on drawing, for a host that draws documents it did not write.

The schema's limits bound what a document may hold, and this bounds what it may cost:
a server or a page sets it around a call, and a drawing still searching for its fit
when the time is up is refused like any other that cannot be drawn. Off unless set, so
a build never depends on how fast its machine is.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from drawspec.errors import DeadlineError

_ends: ContextVar[tuple[float, float] | None] = ContextVar("drawspec_deadline", default=None)


@contextmanager
def within(seconds: float) -> Iterator[None]:
    """Refuse, with `DeadlineError`, any drawing in this block still going after `seconds`.

    Checked before each attempt to fit the drawing and each label wrapped, not by
    interrupting: a render ends shortly after the limit rather than exactly at it. Checked
    once more at the end, for a drawing that does neither (plain text).
    """
    token = _ends.set((time.monotonic() + seconds, seconds))
    try:
        yield
        check()
    finally:
        _ends.reset(token)


def check() -> None:
    """Raise `DeadlineError` when the time `within` allowed is up."""
    limit = _ends.get()
    if limit is not None and time.monotonic() > limit[0]:
        raise DeadlineError(
            f"drawing this took more than the {limit[1]:g} seconds allowed here. Shorten the "
            f"longest label or split the diagram: the time goes on finding a size that fits."
        )


__all__ = ["check", "within"]
