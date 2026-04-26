from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from task_assistant.schemas import DraftTask, EmployeeRecord


def test_draft_roundtrip_payload() -> None:
    timezone = ZoneInfo("Europe/Moscow")
    draft = DraftTask(
        raw_input="Иванов, отчёт до пятницы",
        transcript_text=None,
        task_text="Подготовить отчёт",
        deadline_text="до пятницы",
        deadline_at=datetime(2026, 3, 27, 18, 0, tzinfo=timezone),
        assignee_mentions=["Иванов"],
        recipients=[
            EmployeeRecord(
                key="ivanov",
                full_name="Иванов Иван Иванович",
                email="ivanov@example.com",
            )
        ],
        email_subject="Новая задача: Подготовить отчёт",
        email_body_preview="preview",
    )

    restored = DraftTask.from_payload(draft.to_payload())

    assert restored.raw_input == draft.raw_input
    assert restored.task_text == draft.task_text
    assert restored.deadline_at == draft.deadline_at
    assert restored.recipients[0].email == "ivanov@example.com"
