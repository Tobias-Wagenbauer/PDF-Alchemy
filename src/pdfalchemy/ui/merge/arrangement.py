"""Where the source columns of a merge view go, and which are shown (no Qt).

The sources are ordered left to right on screen; the first ``left_count``
are left of the merged document, the rest right of it. Only as many columns
as fit (:attr:`SourceArrangement.capacity`) can be shown. As a list of
:meth:`~SourceArrangement.rows`, ``None`` stands for the merged document.
"""

from __future__ import annotations

from collections.abc import Sequence


class SourceArrangement:
    """Order, left/right split and visibility of ``count`` source columns.

    By default the first half of the sources (rounded up) is on the left,
    the rest on the right. The first time the capacity is known, the first
    sources (in source order) that fit are shown, half on each side.
    """

    def __init__(self, count: int) -> None:
        self._count = count
        self._order = list(range(count))
        self._left_count = (count + 1) // 2
        self._visible = set(range(count))
        self._capacity: int | None = None

    # -- Queries -----------------------------------------------------------

    def rows(self) -> list[int | None]:
        """Sources left to right, with ``None`` where the merged document is."""
        return [
            *self._order[: self._left_count],
            None,
            *self._order[self._left_count :],
        ]

    def left(self) -> list[int]:
        """Shown sources left of the merged document, left to right."""
        return [s for s in self._order[: self._left_count] if s in self._visible]

    def right(self) -> list[int]:
        """Shown sources right of the merged document, left to right."""
        return [s for s in self._order[self._left_count :] if s in self._visible]

    def is_visible(self, source: int) -> bool:
        return source in self._visible

    @property
    def visible_count(self) -> int:
        return len(self._visible)

    @property
    def capacity(self) -> int | None:
        """How many columns fit, or ``None`` before it's known."""
        return self._capacity

    def has_room(self) -> bool:
        """Whether another column can be shown."""
        return self._capacity is None or len(self._visible) < self._capacity

    # -- Changes -----------------------------------------------------------

    def set_rows(self, rows: Sequence[int | None]) -> None:
        """Rearrange as ``rows`` (see :meth:`rows`).

        Raises :class:`ValueError` unless ``rows`` holds every source once
        and exactly one ``None``.
        """
        sources = [row for row in rows if row is not None]
        if len(rows) - len(sources) != 1 or sorted(sources) != list(range(self._count)):
            raise ValueError(f"Invalid rows: {list(rows)}")
        self._order = sources
        self._left_count = list(rows).index(None)

    def set_visible(self, source: int, visible: bool) -> bool:
        """Show or hide a source's column; ``False`` if there's no room to show it."""
        if not 0 <= source < self._count:
            raise IndexError(f"No source {source}.")
        if visible and source not in self._visible:
            if not self.has_room():
                return False
            self._visible.add(source)
        elif not visible:
            self._visible.discard(source)
        return True

    def set_capacity(self, capacity: int) -> None:
        """Set how many columns fit (at least 1), hiding those that don't.

        The first time, the first sources in source order are kept, split
        evenly left and right (hidden sources go to the outer ends, also
        split evenly). Later, the columns farthest from the merged document
        are hidden first (on the right when both sides are equally far),
        which keeps the shown columns balanced.
        """
        capacity = max(1, capacity)
        if self._capacity is None:
            shown = min(capacity, self._count)
            if shown < self._count:
                self._arrange_balanced(shown)
            self._visible = set(range(shown))
        while len(self._visible) > capacity:
            self._visible.discard(self._outermost_visible())
        self._capacity = capacity

    def _arrange_balanced(self, shown: int) -> None:
        """Put sources ``0..shown-1`` around the merged document, half on each side."""
        visible = list(range(shown))
        hidden = list(range(shown, self._count))
        left_visible = (shown + 1) // 2
        hidden_left = max(0, (self._count + 1) // 2 - left_visible)
        self._order = (
            hidden[:hidden_left] + visible[:left_visible] + visible[left_visible:]
        ) + hidden[hidden_left:]
        self._left_count = hidden_left + left_visible

    def _outermost_visible(self) -> int:
        distances: list[tuple[int, int, int]] = []
        for position, source in enumerate(self._order):
            if source not in self._visible:
                continue
            if position < self._left_count:
                distance, side = self._left_count - position, 0
            else:
                distance, side = position - self._left_count + 1, 1
            distances.append((distance, side, source))
        return max(distances)[2]
