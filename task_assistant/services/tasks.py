from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from task_assistant.formatting import (
    build_cancellation_email_body,
    build_reminder_email_body,
    build_task_email_body,
    short_task_title,
)
from task_assistant.models import Task, TaskRecipient
from task_assistant.schemas import DraftTask, EmployeeRecord, SendReport, TaskListItem
from task_assistant.services.errors import TaskLimitReachedError, TaskNotFoundError
from task_assistant.services.mailer import OutgoingEmail, SmtpMailer

_REMINDER_FLAG_MAP = {
    "day_before": "reminder_day_before_sent",
    "due": "reminder_due_sent",
    "overdue": "reminder_overdue_sent",
}


@dataclass(frozen=True, slots=True)
class CreatedTaskResult:
    task_id: int
    title: str
    deadline_at: datetime
    send_report: SendReport


class TaskService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        mailer: SmtpMailer,
        timezone: ZoneInfo,
    ) -> None:
        self._session_factory = session_factory
        self._mailer = mailer
        self._timezone = timezone

    async def create_task_from_draft(
        self,
        draft: DraftTask,
        *,
        created_by_chat_id: int,
    ) -> CreatedTaskResult:
        async with self._session_factory() as session:
            active_count = await self._count_active_tasks(session)
            if active_count >= 25:
                raise TaskLimitReachedError(
                    "Нельзя хранить больше 25 активных задач. Отмените одну из существующих."
                )

            task = Task(
                title=short_task_title(draft.task_text, max_len=120),
                raw_input=draft.raw_input,
                transcript_text=draft.transcript_text,
                task_text=draft.task_text,
                deadline_at=draft.deadline_at,
                status="active",
                created_at=datetime.now(self._timezone),
                created_by_chat_id=created_by_chat_id,
            )
            for recipient in draft.recipients:
                task.recipients.append(
                    TaskRecipient(
                        employee_key=recipient.key,
                        employee_full_name=recipient.full_name,
                        employee_email=recipient.email,
                    )
                )

            session.add(task)
            await session.commit()

        send_report = await self._send_initial_notifications(task)
        await self._mark_sent_flags(task.id, "initial_sent", send_report.sent_recipient_emails)

        return CreatedTaskResult(
            task_id=task.id,
            title=task.title,
            deadline_at=task.deadline_at,
            send_report=send_report,
        )

    async def list_active_tasks(self, *, limit: int = 25) -> list[TaskListItem]:
        async with self._session_factory() as session:
            statement = (
                select(Task)
                .options(selectinload(Task.recipients))
                .where(Task.status == "active")
                .order_by(Task.deadline_at.asc())
                .limit(limit)
            )
            rows = await session.scalars(statement)
            tasks = rows.all()
            return [self._to_task_list_item(task) for task in tasks]

    async def list_active_deadlines(self) -> list[tuple[int, datetime]]:
        async with self._session_factory() as session:
            statement = select(Task.id, Task.deadline_at).where(Task.status == "active")
            rows = await session.execute(statement)
            return [(task_id, deadline_at) for task_id, deadline_at in rows.all()]

    async def cancel_task(self, task_id: int) -> SendReport:
        async with self._session_factory() as session:
            task = await self._get_task(session, task_id, require_active=True)
            task.status = "cancelled"
            await session.commit()

        send_report = await self._send_cancellation_notifications(task)
        await self._mark_sent_flags(
            task_id,
            "cancelled_notice_sent",
            send_report.sent_recipient_emails,
        )
        return send_report

    async def send_reminder(self, task_id: int, reminder_kind: str) -> SendReport:
        flag_name = _REMINDER_FLAG_MAP.get(reminder_kind)
        if flag_name is None:
            return SendReport()

        async with self._session_factory() as session:
            task = await self._get_task(session, task_id, require_active=True)
            pending_messages = [
                OutgoingEmail(
                    recipient_email=recipient.employee_email,
                    subject=self._reminder_subject(task.title, reminder_kind),
                    body=build_reminder_email_body(
                        recipient_name=recipient.employee_full_name,
                        task_text=task.task_text,
                        deadline_at=task.deadline_at,
                        timezone=self._timezone,
                        reminder_kind=reminder_kind,
                    ),
                )
                for recipient in task.recipients
                if not getattr(recipient, flag_name)
            ]

        if not pending_messages:
            return SendReport()

        send_report = await self._mailer.send_many(pending_messages)
        await self._mark_sent_flags(task_id, flag_name, send_report.sent_recipient_emails)
        return send_report

    async def _send_initial_notifications(self, task: Task) -> SendReport:
        messages = [
            OutgoingEmail(
                recipient_email=recipient.employee_email,
                subject=f"Новая задача: {task.title}",
                body=build_task_email_body(
                    recipient_name=recipient.employee_full_name,
                    task_text=task.task_text,
                    deadline_at=task.deadline_at,
                    timezone=self._timezone,
                ),
            )
            for recipient in task.recipients
        ]
        return await self._mailer.send_many(messages)

    async def _send_cancellation_notifications(self, task: Task) -> SendReport:
        messages = [
            OutgoingEmail(
                recipient_email=recipient.employee_email,
                subject=f"Задача отменена: {task.title}",
                body=build_cancellation_email_body(
                    recipient_name=recipient.employee_full_name,
                    task_text=task.task_text,
                    deadline_at=task.deadline_at,
                    timezone=self._timezone,
                ),
            )
            for recipient in task.recipients
        ]
        return await self._mailer.send_many(messages)

    async def _mark_sent_flags(
        self,
        task_id: int,
        flag_name: str,
        recipient_emails: tuple[str, ...],
    ) -> None:
        if not recipient_emails:
            return

        async with self._session_factory() as session:
            task = await self._get_task(session, task_id, require_active=False)
            emails = set(recipient_emails)
            for recipient in task.recipients:
                if recipient.employee_email in emails:
                    setattr(recipient, flag_name, True)
            await session.commit()

    async def _count_active_tasks(self, session: AsyncSession) -> int:
        statement = select(func.count(Task.id)).where(Task.status == "active")
        count = await session.scalar(statement)
        return int(count or 0)

    async def _get_task(
        self,
        session: AsyncSession,
        task_id: int,
        *,
        require_active: bool,
    ) -> Task:
        statement = select(Task).options(selectinload(Task.recipients)).where(Task.id == task_id)
        task = await session.scalar(statement)
        if task is None or (require_active and task.status != "active"):
            raise TaskNotFoundError("Задача не найдена.")
        return task

    @staticmethod
    def _reminder_subject(title: str, reminder_kind: str) -> str:
        subject_map = {
            "day_before": "Напоминание: завтра срок по задаче",
            "due": "Напоминание: сегодня срок по задаче",
            "overdue": "Задача просрочена",
        }
        prefix = subject_map.get(reminder_kind, "Напоминание по задаче")
        return f"{prefix}: {title}"

    @staticmethod
    def _to_task_list_item(task: Task) -> TaskListItem:
        recipients = tuple(
            EmployeeRecord(
                key=recipient.employee_key,
                full_name=recipient.employee_full_name,
                email=recipient.employee_email,
            )
            for recipient in task.recipients
        )
        return TaskListItem(
            task_id=task.id,
            title=task.title,
            deadline_at=task.deadline_at,
            recipients=recipients,
        )

