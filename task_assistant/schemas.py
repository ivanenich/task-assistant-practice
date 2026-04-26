from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class EmployeeRecord:
    key: str
    full_name: str
    email: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LLMExtraction:
    assignee_mentions: list[str]
    task_text: str
    deadline_text: str


@dataclass(frozen=True, slots=True)
class TaskListItem:
    task_id: int
    title: str
    deadline_at: datetime
    recipients: tuple[EmployeeRecord, ...]


@dataclass(frozen=True, slots=True)
class DeliveryFailure:
    recipient_email: str
    reason: str


@dataclass(slots=True)
class DraftTask:
    raw_input: str
    transcript_text: str | None
    task_text: str
    deadline_text: str
    deadline_at: datetime
    assignee_mentions: list[str]
    recipients: list[EmployeeRecord]
    email_subject: str
    email_body_preview: str

    def to_payload(self) -> dict[str, Any]:
        return {
            "raw_input": self.raw_input,
            "transcript_text": self.transcript_text,
            "task_text": self.task_text,
            "deadline_text": self.deadline_text,
            "deadline_at": self.deadline_at.isoformat(),
            "assignee_mentions": list(self.assignee_mentions),
            "recipients": [
                {
                    "key": recipient.key,
                    "full_name": recipient.full_name,
                    "email": recipient.email,
                    "aliases": list(recipient.aliases),
                }
                for recipient in self.recipients
            ],
            "email_subject": self.email_subject,
            "email_body_preview": self.email_body_preview,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "DraftTask":
        recipients = [
            EmployeeRecord(
                key=item["key"],
                full_name=item["full_name"],
                email=item["email"],
                aliases=tuple(item.get("aliases", [])),
            )
            for item in payload["recipients"]
        ]
        return cls(
            raw_input=payload["raw_input"],
            transcript_text=payload.get("transcript_text"),
            task_text=payload["task_text"],
            deadline_text=payload["deadline_text"],
            deadline_at=datetime.fromisoformat(payload["deadline_at"]),
            assignee_mentions=list(payload.get("assignee_mentions", [])),
            recipients=recipients,
            email_subject=payload["email_subject"],
            email_body_preview=payload["email_body_preview"],
        )


@dataclass(slots=True)
class MentionResolution:
    resolved: list[EmployeeRecord] = field(default_factory=list)
    unresolved_mentions: list[str] = field(default_factory=list)
    ambiguous_mentions: dict[str, list[EmployeeRecord]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SendReport:
    failures: tuple[DeliveryFailure, ...] = ()
    sent_recipient_emails: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.failures
