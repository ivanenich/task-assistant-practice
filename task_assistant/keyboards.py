from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from task_assistant.formatting import format_deadline, short_task_title
from task_assistant.schemas import TaskListItem


def build_confirmation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Отправить", callback_data="draft:send"),
                InlineKeyboardButton(text="Отменить", callback_data="draft:discard"),
            ]
        ]
    )


def build_task_cancel_keyboard(
    items: list[TaskListItem],
    *,
    timezone,
) -> InlineKeyboardMarkup:
    rows = []
    for index, item in enumerate(items, start=1):
        label = f"{index}. {short_task_title(item.title, 28)}"
        deadline = format_deadline(item.deadline_at, timezone)
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{label} | {deadline}",
                    callback_data=f"task:cancel:{item.task_id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)

