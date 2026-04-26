from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from task_assistant.services.deadlines import DeadlineParser


def test_deadline_defaults_to_18_00_when_time_not_provided() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    parser = DeadlineParser(timezone)
    now = datetime(2026, 3, 25, 10, 0, tzinfo=timezone)

    parsed = parser.parse("27 марта", now=now)

    assert parsed.year == 2026
    assert parsed.month == 3
    assert parsed.day == 27
    assert parsed.hour == 18
    assert parsed.minute == 0


def test_deadline_keeps_explicit_time() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    parser = DeadlineParser(timezone)
    now = datetime(2026, 3, 25, 10, 0, tzinfo=timezone)

    parsed = parser.parse("завтра к 14:30", now=now)

    assert parsed.day == 26
    assert parsed.hour == 14
    assert parsed.minute == 30


def test_deadline_supports_weekday_with_preposition() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    parser = DeadlineParser(timezone)
    now = datetime(2026, 3, 25, 10, 0, tzinfo=timezone)

    parsed = parser.parse("до понедельника", now=now)

    assert parsed.year == 2026
    assert parsed.month == 3
    assert parsed.day == 30
    assert parsed.hour == 18
    assert parsed.minute == 0


def test_deadline_does_not_confuse_date_with_time() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    parser = DeadlineParser(timezone)
    now = datetime(2026, 3, 25, 10, 0, tzinfo=timezone)

    parsed = parser.parse("26.03 14:30", now=now)

    assert parsed.year == 2026
    assert parsed.month == 3
    assert parsed.day == 26
    assert parsed.hour == 14
    assert parsed.minute == 30
