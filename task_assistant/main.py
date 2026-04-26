from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiogram import Bot

from task_assistant.bot import AppServices, build_dispatcher
from task_assistant.config import load_settings
from task_assistant.db import build_engine, build_session_factory, init_db
from task_assistant.services.deadlines import DeadlineParser
from task_assistant.services.drafts import DraftService
from task_assistant.services.employees import EmployeeDirectory
from task_assistant.services.gigachat import GigaChatTaskParser
from task_assistant.services.mailer import SmtpMailer
from task_assistant.services.reminders import ReminderService
from task_assistant.services.sessions import SessionService
from task_assistant.services.speech import SpeechRecognitionService
from task_assistant.services.tasks import TaskService


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


async def run() -> None:
    configure_logging()

    base_dir = Path.cwd()
    settings = load_settings(base_dir)
    settings.validate()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.audio_storage_dir.mkdir(parents=True, exist_ok=True)

    directory = EmployeeDirectory.from_file(settings.employees_path)

    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    await init_db(engine)

    deadline_parser = DeadlineParser(settings.timezone)
    session_service = SessionService(session_factory, settings.timezone)
    speech_service = SpeechRecognitionService(settings)
    mailer = SmtpMailer(settings)
    task_service = TaskService(session_factory, mailer, settings.timezone)
    scheduler = AsyncIOScheduler(timezone=settings.timezone)
    reminder_service = ReminderService(scheduler, settings.timezone)
    reminder_service.attach_task_service(task_service)
    reminder_service.start()
    await reminder_service.restore_jobs()

    llm_parser = GigaChatTaskParser(settings, directory)
    draft_service = DraftService(
        parser=llm_parser,
        directory=directory,
        deadline_parser=deadline_parser,
        timezone=settings.timezone,
    )

    services = AppServices(
        settings=settings,
        sessions=session_service,
        drafts=draft_service,
        tasks=task_service,
        reminders=reminder_service,
        speech=speech_service,
    )

    dispatcher = build_dispatcher(services)
    bot = Bot(token=settings.telegram_bot_token)

    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()
        if scheduler.running:
            scheduler.shutdown(wait=False)
        await engine.dispose()


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
