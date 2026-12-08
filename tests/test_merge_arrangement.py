"""``SourceArrangement``: column order, left/right split and what fits."""

from __future__ import annotations

import pytest

from pdfalchemy.ui.merge.arrangement import SourceArrangement


def test_first_sources_shown_split_evenly_once_capacity_is_known():
    arrangement = SourceArrangement(5)
    assert arrangement.rows() == [0, 1, 2, None, 3, 4]
    assert arrangement.has_room()

    arrangement.set_capacity(3)
    assert (arrangement.left(), arrangement.right()) == ([0, 1], [2])
    # The hidden sources sit at the outer ends, split evenly too.
    assert arrangement.rows() == [3, 0, 1, None, 2, 4]
    assert not arrangement.has_room()


@pytest.mark.parametrize(
    ("count", "capacity", "left", "right"),
    [(6, 4, [0, 1], [2, 3]), (6, 1, [0], []), (4, 6, [0, 1], [2, 3])],
)
def test_shown_sources_are_balanced(count, capacity, left, right):
    arrangement = SourceArrangement(count)
    arrangement.set_capacity(capacity)
    assert (arrangement.left(), arrangement.right()) == (left, right)
    rows = arrangement.rows()
    divider = rows.index(None)
    assert abs(divider - (len(rows) - 1 - divider)) <= 1


def test_shrinking_hides_the_outermost_columns_and_growing_shows_none():
    arrangement = SourceArrangement(4)  # 0 1 | 2 3
    arrangement.set_capacity(4)
    arrangement.set_capacity(2)
    # 0 and 3 are equally far out; the right one goes first.
    assert (arrangement.left(), arrangement.right()) == ([1], [2])
    arrangement.set_capacity(4)
    assert arrangement.visible_count == 2


def test_showing_needs_room():
    arrangement = SourceArrangement(3)
    arrangement.set_capacity(2)  # [2 hidden] 0 | 1
    assert not arrangement.set_visible(2, True)
    assert arrangement.set_visible(0, False)
    assert arrangement.set_visible(2, True)
    assert (arrangement.left(), arrangement.right()) == ([2], [1])


def test_rows_rearrange_sides_and_order():
    arrangement = SourceArrangement(3)
    arrangement.set_rows([2, None, 1, 0])
    assert (arrangement.left(), arrangement.right()) == ([2], [1, 0])
    with pytest.raises(ValueError):
        arrangement.set_rows([2, 1, 0])
    with pytest.raises(ValueError):
        arrangement.set_rows([2, None, 1, 1])
