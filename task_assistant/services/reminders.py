from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

if TYPE_CHECKING:
    from task_assistant.services.tasks import TaskService


class ReminderService:
    def __init__(self, scheduler: AsyncIOScheduler, timezone: ZoneInfo) -> None:
        self._scheduler = scheduler
        self._timezone = timezone
        self._task_service: TaskService | None = None

    def attach_task_service(self, task_service: "TaskService") -> None:
        self._task_service = task_service

    def start(self) -> None:
        if not self._scheduler.running:
            self._scheduler.start()

    async def restore_jobs(self) -> None:
        if self._task_service is None:
            return

        active_tasks = await self._task_service.list_active_deadlines()
        for task_id, deadline_at in active_tasks:
            self.schedule_task(task_id, deadline_at)

    def schedule_task(self, task_id: int, deadline_at: datetime) -> None:
        now = datetime.now(self._timezone)
        jobs = {
            "day_before": deadline_at - timedelta(days=1),
            "due": deadline_at,
            "overdue": deadline_at + timedelta(days=1),
        }
        for kind, run_date in jobs.items():
            if run_date <= now:
                continue
            self._scheduler.add_job(
                self.send_reminder_job,
                "date",
                run_date=run_date,
                args=[task_id, kind],
                id=self._job_id(task_id, kind),
                replace_existing=True,
            )

    def remove_task_jobs(self, task_id: int) -> None:
        for kind in ("day_before", "due", "overdue"):
            job_id = self._job_id(task_id, kind)
            if self._scheduler.get_job(job_id):
                self._scheduler.remove_job(job_id)

    async def send_reminder_job(self, task_id: int, reminder_kind: str) -> None:
        if self._task_service is None:
            return
        await self._task_service.send_reminder(task_id, reminder_kind)

    @staticmethod
    def _job_id(task_id: int, reminder_kind: str) -> str:
        return f"task:{task_id}:{reminder_kind}"
