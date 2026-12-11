"""Tests for the pure helper functions in the map script. No internet needed."""

import numpy as np

from src.maps.first_map import (diverging_breaks, format_growth_pct, format_number,
                                format_signed, quantile_breaks)


def test_quantile_breaks_are_increasing_and_cover_the_data():
    values = [1, 1, 2, 3, 5, 8, 13, 21, 1000]
    breaks = quantile_breaks(values, 4)
    assert breaks == sorted(set(breaks))
    assert breaks[0] == 1 and breaks[-1] == 1000


def test_quantile_breaks_handles_constant_data():
    breaks = quantile_breaks([5, 5, 5], 4)
    assert len(breaks) == 2 and breaks[0] < breaks[1]


def test_diverging_breaks_meet_at_zero():
    breaks = diverging_breaks(np.array([-100, -10, -1, 0, 2, 20, 200, 2000]), 2)
    assert breaks == sorted(breaks)
    assert 0.0 in breaks
    assert breaks[0] == -100 and breaks[-1] == 2000


def test_formatters():
    assert format_number(1234.6) == "1,235"
    assert format_number(float("nan")) == "n/a"
    assert format_signed(1204.2) == "+1,204"
    assert format_signed(-310) == "-310"
    assert format_growth_pct(float("nan")).startswith("n/a")
    assert format_growth_pct(12.4) == "+12%"
