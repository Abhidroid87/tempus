from datetime import date
from zoneinfo import ZoneInfo

import pytest

from tempus import windows as tw


def test_parse_and_format_round_trip():
    w = tw.parse("Weekdays 18:00-21:00; sat 10-13")
    assert w == [{"days": [0, 1, 2, 3, 4], "start": "18:00", "end": "21:00"},
                 {"days": [5], "start": "10:00", "end": "13:00"}]
    assert tw.format(w) == "Mon-Fri 18:00-21:00; Sat 10:00-13:00"
    assert tw.parse(tw.format(w)) == w
    assert tw.parse("any") is None and tw.parse("") is None


def test_bad_input_is_rejected_not_guessed():
    with pytest.raises(tw.WindowError):
        tw.parse("after work")
    assert tw.validate([{"days": [9], "start": "18:00", "end": "21:00"}, {"start": "x"}]) is None


def test_materialize_handles_weekdays_and_midnight():
    zone = ZoneInfo("Asia/Kolkata")
    spans = tw.materialize([{"days": [4], "start": "22:00", "end": "01:00"}], date(2026, 12, 11), date(2026, 12, 13), zone)
    assert len(spans) == 1  # Fri 11 Dec only
    start, end = spans[0]
    assert (start.day, start.hour, end.day, end.hour) == (11, 22, 12, 1)


def test_validate_accepts_day_names_and_treats_full_days_as_any():
    assert tw.validate([{"days": ["mon", "Tuesday", 2], "start": "18:00", "end": "21:00"}]) == \
        [{"days": [0, 1, 2], "start": "18:00", "end": "21:00"}]
    assert tw.validate([{"days": list(range(7)), "start": "00:00", "end": "23:59"}]) is None
    assert tw.validate([{"days": list(range(7)), "start": "00:00", "end": "24:00"}]) is None
    assert tw.validate([{"days": [0, 1, 2, 3, 4], "start": "00:00", "end": "24:00"}]) is not None  # weekdays only
    assert tw.validate([{"days": list(range(7)), "start": "22:00", "end": "06:00"}]) is not None  # nights only
