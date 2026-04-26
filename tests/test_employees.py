from __future__ import annotations

from task_assistant.schemas import EmployeeRecord
from task_assistant.services.employees import EmployeeDirectory


def test_resolve_exact_mention() -> None:
    directory = EmployeeDirectory(
        [
            EmployeeRecord(
                key="ivanov",
                full_name="Иванов Иван Иванович",
                email="ivanov@example.com",
                aliases=("Иванов",),
            )
        ]
    )

    resolution = directory.resolve_mentions(["Иванов"])

    assert [item.key for item in resolution.resolved] == ["ivanov"]
    assert resolution.unresolved_mentions == []
    assert resolution.ambiguous_mentions == {}


def test_resolve_ambiguous_surname() -> None:
    directory = EmployeeDirectory(
        [
            EmployeeRecord(
                key="ivanov-1",
                full_name="Иванов Иван Иванович",
                email="ivanov1@example.com",
                aliases=("Иванов",),
            ),
            EmployeeRecord(
                key="ivanov-2",
                full_name="Иванов Пётр Сергеевич",
                email="ivanov2@example.com",
                aliases=("Иванов",),
            ),
        ]
    )

    resolution = directory.resolve_mentions(["Иванов"])

    assert resolution.resolved == []
    assert "Иванов" in resolution.ambiguous_mentions

