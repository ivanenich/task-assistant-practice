from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from task_assistant.schemas import DraftTask, EmployeeRecord, LLMExtraction
from task_assistant.services.deadlines import DeadlineParser
from task_assistant.services.drafts import DraftService
from task_assistant.services.employees import EmployeeDirectory
from task_assistant.services.errors import DraftClarificationError
from task_assistant.services.sessions import (
    AWAITING_CLARIFICATION,
    SessionSnapshot,
)


class FakeParser:
    def __init__(self, extraction: LLMExtraction) -> None:
        self._extraction = extraction

    async def parse_task(self, raw_text: str) -> LLMExtraction:
        return self._extraction


def _build_directory() -> EmployeeDirectory:
    return EmployeeDirectory(
        [
            EmployeeRecord(
                key="ivanov",
                full_name="Иванов Иван Иванович",
                email="ivanov@example.com",
                aliases=("Иванов",),
            )
        ]
    )


def _build_service(extraction: LLMExtraction) -> DraftService:
    timezone = ZoneInfo("Europe/Moscow")
    return DraftService(
        parser=FakeParser(extraction),  # type: ignore[arg-type]
        directory=_build_directory(),
        deadline_parser=DeadlineParser(timezone),
        timezone=timezone,
    )


def test_compose_input_uses_pending_context() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    snapshot = SessionSnapshot(
        chat_id=1,
        auth_state="authenticated",
        dialog_state=AWAITING_CLARIFICATION,
        draft=None,
        pending_input="Иванову подготовить отчет",
        pending_transcript_text=None,
    )
    service = _build_service(
        LLMExtraction(
            assignee_mentions=["Иванов"],
            task_text="Подготовить отчет",
            deadline_text="завтра",
        )
    )

    raw_input, merged_transcript = service.compose_input(
        "до пятницы",
        transcript_text=None,
        previous_session=snapshot,
    )

    assert raw_input == "Иванову подготовить отчет\nУточнение: до пятницы"
    assert merged_transcript is None


def test_build_draft_returns_clarification_error_for_past_deadline() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    service = DraftService(
        parser=FakeParser(
            LLMExtraction(
                assignee_mentions=["Иванов"],
                task_text="Подготовить отчет",
                deadline_text="вчера",
            )
        ),  # type: ignore[arg-type]
        directory=_build_directory(),
        deadline_parser=DeadlineParser(timezone),
        timezone=timezone,
    )

    try:
        asyncio.run(service.build_draft("Иванову подготовить отчет вчера"))
    except DraftClarificationError:
        return

    raise AssertionError("Expected DraftClarificationError for a past deadline")


def test_compose_input_prefers_existing_draft_when_present() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    draft = DraftTask(
        raw_input="Иванову подготовить отчет",
        transcript_text=None,
        task_text="Подготовить отчет",
        deadline_text="завтра",
        deadline_at=datetime(2026, 4, 18, 18, 0, tzinfo=timezone),
        assignee_mentions=["Иванов"],
        recipients=[
            EmployeeRecord(
                key="ivanov",
                full_name="Иванов Иван Иванович",
                email="ivanov@example.com",
            )
        ],
        email_subject="Новая задача: Подготовить отчет",
        email_body_preview="preview",
    )
    snapshot = SessionSnapshot(
        chat_id=1,
        auth_state="authenticated",
        dialog_state="awaiting_confirmation",
        draft=draft,
        pending_input="какой-то старый pending",
        pending_transcript_text="старый transcript",
    )
    service = _build_service(
        LLMExtraction(
            assignee_mentions=["Иванов"],
            task_text="Подготовить отчет",
            deadline_text="завтра",
        )
    )

    raw_input, merged_transcript = service.compose_input(
        "добавь таблицу в Excel",
        transcript_text="добавь таблицу в Excel",
        previous_session=snapshot,
    )

    assert raw_input == "Иванову подготовить отчет\nУточнение: добавь таблицу в Excel"
    assert merged_transcript == "добавь таблицу в Excel"
