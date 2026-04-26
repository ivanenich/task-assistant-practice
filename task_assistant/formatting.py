from __future__ import annotations

from datetime import datetime
from textwrap import shorten
from zoneinfo import ZoneInfo

from task_assistant.schemas import DraftTask, EmployeeRecord, TaskListItem

WEEKDAYS_RU = {
    0: "понедельник",
    1: "вторник",
    2: "среда",
    3: "четверг",
    4: "пятница",
    5: "суббота",
    6: "воскресенье",
}


def normalize_whitespace(value: str) -> str:
    return " ".join(value.split())


def format_deadline(value: datetime, timezone: ZoneInfo) -> str:
    localized = value.astimezone(timezone)
    weekday = WEEKDAYS_RU[localized.weekday()]
    return localized.strftime(f"%d.%m.%Y %H:%M ({weekday})")


def short_task_title(task_text: str, max_len: int = 80) -> str:
    return shorten(normalize_whitespace(task_text), width=max_len, placeholder="...")


def format_recipient(recipient: EmployeeRecord) -> str:
    return f"{recipient.full_name} ({recipient.email})"


def build_confirmation_text(draft: DraftTask, timezone: ZoneInfo) -> str:
    recipients = "\n".join(f"- {format_recipient(item)}" for item in draft.recipients)
    deadline = format_deadline(draft.deadline_at, timezone)
    return (
        "Понял задачу так:\n\n"
        f"Задача: {draft.task_text}\n"
        f"Срок: {deadline}\n"
        f"Адресаты:\n{recipients}\n\n"
        "Тема письма:\n"
        f"{draft.email_subject}\n\n"
        "Текст письма:\n"
        f"{draft.email_body_preview}\n\n"
        "Если нужно, пришлите уточнение текстом или голосом.\n"
        "Если всё верно, нажмите «Отправить».\n"
        "Если нужно отменить черновик без отправки писем, нажмите «Отменить»."
    )


def build_task_email_body(
    *,
    recipient_name: str,
    task_text: str,
    deadline_at: datetime,
    timezone: ZoneInfo,
) -> str:
    deadline = format_deadline(deadline_at, timezone)
    return (
        f"Здравствуйте, {recipient_name}!\n\n"
        "Вам поставлена задача:\n"
        f"{task_text}\n\n"
        f"Срок: {deadline}\n"
    )


def build_task_email_preview(task_text: str, deadline_at: datetime, timezone: ZoneInfo) -> str:
    deadline = format_deadline(deadline_at, timezone)
    return (
        "Здравствуйте, <Имя сотрудника>!\n\n"
        "Вам поставлена задача:\n"
        f"{task_text}\n\n"
        f"Срок: {deadline}\n"
    )


def build_reminder_email_body(
    *,
    recipient_name: str,
    task_text: str,
    deadline_at: datetime,
    timezone: ZoneInfo,
    reminder_kind: str,
) -> str:
    deadline = format_deadline(deadline_at, timezone)
    subject_map = {
        "day_before": "Напоминание: завтра срок по задаче",
        "due": "Напоминание: сегодня срок по задаче",
        "overdue": "Задача просрочена",
    }
    title = subject_map.get(reminder_kind, "Напоминание по задаче")
    return (
        f"Здравствуйте, {recipient_name}!\n\n"
        f"{title}.\n\n"
        "Задача:\n"
        f"{task_text}\n\n"
        f"Срок: {deadline}\n"
    )


def build_cancellation_email_body(
    *,
    recipient_name: str,
    task_text: str,
    deadline_at: datetime,
    timezone: ZoneInfo,
) -> str:
    deadline = format_deadline(deadline_at, timezone)
    return (
        f"Здравствуйте, {recipient_name}!\n\n"
        "Задача отменена.\n\n"
        "Текст задачи:\n"
        f"{task_text}\n\n"
        f"Изначальный срок: {deadline}\n"
    )


def build_task_list_text(items: list[TaskListItem], timezone: ZoneInfo) -> str:
    if not items:
        return "Активных задач нет."

    lines = ["Активные задачи:"]
    for index, item in enumerate(items, start=1):
        lines.append(
            f"{index}) {item.title} — до {format_deadline(item.deadline_at, timezone)}"
        )
    return "\n".join(lines)
