from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import dateparser
from dateparser.search import search_dates

from task_assistant.formatting import normalize_whitespace
from task_assistant.services.errors import DeadlineParseError

_LEADING_PREPOSITION_RE = re.compile(r"^(?:до|к)\s+", re.IGNORECASE)
_HOUR_MINUTE_RE = re.compile(r"\b(\d{1,2})[:.](\d{2})\b")
_HOUR_ONLY_RE = re.compile(r"\b[кв]\s+(\d{1,2})\b", re.IGNORECASE)
_WEEKDAY_INFLECTIONS = {
    "понедельника": "понедельник",
    "вторника": "вторник",
    "среды": "среда",
    "четверга": "четверг",
    "пятницы": "пятница",
    "субботы": "суббота",
    "воскресенья": "воскресенье",
}


class DeadlineParser:
    def __init__(self, timezone: ZoneInfo, default_hour: int = 18) -> None:
        self._timezone = timezone
        self._default_hour = default_hour

    def parse(self, raw_deadline: str, *, now: datetime | None = None) -> datetime:
        reference = now or datetime.now(self._timezone)
        cleaned = normalize_whitespace(raw_deadline).strip(" ,.;")
        if not cleaned:
            raise DeadlineParseError("Не удалось определить срок. Уточните дату или время.")
        normalized = self._normalize_deadline_phrase(cleaned)

        settings = {
            "RELATIVE_BASE": reference,
            "PREFER_DATES_FROM": "future",
            "TIMEZONE": self._timezone.key,
            "TO_TIMEZONE": self._timezone.key,
            "RETURN_AS_TIMEZONE_AWARE": True,
            "DATE_ORDER": "DMY",
        }

        parsed = dateparser.parse(normalized, languages=["ru", "en"], settings=settings)
        if parsed is None:
            matches = search_dates(normalized, languages=["ru", "en"], settings=settings)
            if matches:
                parsed = matches[0][1]

        if parsed is None:
            raise DeadlineParseError(
                f"Не удалось разобрать срок «{raw_deadline}». Уточните дату и время."
            )

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=self._timezone)
        parsed = parsed.astimezone(self._timezone).replace(second=0, microsecond=0)

        explicit_time = self._extract_explicit_time(normalized)
        if explicit_time is None:
            parsed = parsed.replace(hour=self._default_hour, minute=0)
        else:
            parsed = parsed.replace(hour=explicit_time[0], minute=explicit_time[1])

        if parsed <= reference:
            raise DeadlineParseError(
                f"Получился срок в прошлом: {parsed.strftime('%d.%m.%Y %H:%M')}. "
                "Уточните дедлайн."
            )

        return parsed

    @staticmethod
    def _normalize_deadline_phrase(value: str) -> str:
        normalized = value.lower().replace("ё", "е")
        normalized = _LEADING_PREPOSITION_RE.sub("", normalized)
        for source, target in _WEEKDAY_INFLECTIONS.items():
            normalized = re.sub(rf"\b{source}\b", target, normalized)
        return normalized

    @staticmethod
    def _extract_explicit_time(value: str) -> tuple[int, int] | None:
        for exact in _HOUR_MINUTE_RE.finditer(value):
            hour = int(exact.group(1))
            minute = int(exact.group(2))
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return hour, minute

        hour_only = _HOUR_ONLY_RE.search(value)
        if hour_only:
            return int(hour_only.group(1)), 0

        return None
