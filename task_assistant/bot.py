from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from task_assistant.config import Settings
from task_assistant.formatting import build_confirmation_text, build_task_list_text
from task_assistant.keyboards import build_confirmation_keyboard, build_task_cancel_keyboard
from task_assistant.services.drafts import DraftService
from task_assistant.services.errors import (
    DraftClarificationError,
    ExternalServiceError,
    TaskLimitReachedError,
    TaskNotFoundError,
)
from task_assistant.services.reminders import ReminderService
from task_assistant.services.sessions import (
    AWAITING_CLARIFICATION,
    AWAITING_CONFIRMATION,
    AWAITING_PASSWORD,
    SessionService,
)
from task_assistant.services.speech import SpeechRecognitionService
from task_assistant.services.tasks import TaskService

logger = logging.getLogger(__name__)


HELP_TEXT = (
    "Доступные команды:\n"
    "/start — войти в систему\n"
    "/logout — выйти из системы\n"
    "/cancel_task — показать активные задачи для отмены\n"
    "/reset — сбросить текущий черновик или уточнение\n"
    "/help — показать справку\n\n"
    "После входа просто пришлите задачу текстом или голосом."
)


@dataclass(frozen=True, slots=True)
class AppServices:
    settings: Settings
    sessions: SessionService
    drafts: DraftService
    tasks: TaskService
    reminders: ReminderService
    speech: SpeechRecognitionService


def build_dispatcher(services: AppServices) -> Dispatcher:
    dispatcher = Dispatcher()
    router = Router()

    @router.message(CommandStart())
    async def command_start(message: Message) -> None:
        if message.chat is None:
            return

        active_chat_id = await services.sessions.get_active_chat_id()
        if active_chat_id and active_chat_id != message.chat.id:
            await message.answer(
                "Помощник уже авторизован в другом чате. Сначала выполните /logout там."
            )
            return

        snapshot = await services.sessions.get_snapshot(message.chat.id)
        if snapshot.is_authenticated:
            await message.answer(
                "Вы уже вошли. Пришлите задачу текстом или голосовым сообщением."
            )
            return

        await services.sessions.start_login(message.chat.id)
        await message.answer("Введите пароль.")

    @router.message(Command("help"))
    async def command_help(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @router.message(Command("logout"))
    async def command_logout(message: Message) -> None:
        if message.chat is None:
            return

        await services.sessions.logout(message.chat.id)
        await message.answer("Вы вышли из системы. Для повторного входа отправьте /start.")

    @router.message(Command("reset"))
    async def command_reset(message: Message) -> None:
        if message.chat is None:
            return
        if not await _ensure_authenticated(message, services):
            return

        await services.sessions.clear_draft(message.chat.id)
        await message.answer("Текущий черновик и уточнения сброшены. Пришлите новую задачу.")

    @router.message(Command("cancel_task"))
    async def command_cancel_task(message: Message) -> None:
        if message.chat is None:
            return
        if not await _ensure_authenticated(message, services):
            return

        items = await services.tasks.list_active_tasks(limit=25)
        if not items:
            await message.answer("Активных задач нет.")
            return

        await message.answer(
            build_task_list_text(items, services.settings.timezone),
            reply_markup=build_task_cancel_keyboard(
                items,
                timezone=services.settings.timezone,
            ),
        )

    @router.callback_query(F.data == "draft:send")
    async def callback_send_draft(callback: CallbackQuery) -> None:
        if callback.message is None or callback.message.chat is None:
            await callback.answer()
            return
        if not await _ensure_authenticated_callback(callback, services):
            return

        snapshot = await services.sessions.get_snapshot(callback.message.chat.id)
        if snapshot.draft is None:
            await callback.answer("Черновик уже неактуален.", show_alert=True)
            return

        try:
            result = await services.tasks.create_task_from_draft(
                snapshot.draft,
                created_by_chat_id=callback.message.chat.id,
            )
        except TaskLimitReachedError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

        await services.sessions.clear_draft(callback.message.chat.id)
        services.reminders.schedule_task(result.task_id, result.deadline_at)

        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=None)

        answer = "Задача отправлена."
        if result.send_report.failures:
            failures = "\n".join(
                f"- {item.recipient_email}: {item.reason}"
                for item in result.send_report.failures
            )
            answer += f"\n\nНе удалось отправить часть писем:\n{failures}"
        await callback.message.answer(answer)
        await callback.answer()

    @router.callback_query(F.data == "draft:discard")
    async def callback_discard_draft(callback: CallbackQuery) -> None:
        if callback.message is None or callback.message.chat is None:
            await callback.answer()
            return
        if not await _ensure_authenticated_callback(callback, services):
            return

        await services.sessions.clear_draft(callback.message.chat.id)
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("Черновик отменён. Пришлите новую задачу.")
        await callback.answer()

    @router.callback_query(F.data.startswith("task:cancel:"))
    async def callback_cancel_task(callback: CallbackQuery) -> None:
        if callback.message is None or callback.message.chat is None:
            await callback.answer()
            return
        if not await _ensure_authenticated_callback(callback, services):
            return

        _, _, raw_task_id = callback.data.partition("task:cancel:")
        try:
            task_id = int(raw_task_id)
        except ValueError:
            await callback.answer("Некорректный идентификатор задачи.", show_alert=True)
            return

        try:
            report = await services.tasks.cancel_task(task_id)
        except TaskNotFoundError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

        services.reminders.remove_task_jobs(task_id)
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=None)

        answer = "Задача отменена."
        if report.failures:
            failures = "\n".join(
                f"- {item.recipient_email}: {item.reason}" for item in report.failures
            )
            answer += f"\n\nНе удалось отправить часть уведомлений:\n{failures}"
        await callback.message.answer(answer)
        await callback.answer()

    @router.message(F.voice)
    async def voice_message(message: Message, bot: Bot) -> None:
        if message.chat is None or message.voice is None:
            return
        if not await _ensure_authenticated(message, services):
            return
        if not services.speech.enabled:
            await message.answer(
                "Голосовой ввод отключён. Пришлите задачу текстом или включите ASR в конфиге."
            )
            return

        transcript = await _transcribe_media(message, bot, services, suffix=".ogg")
        if transcript is None:
            return
        await _process_task_input(
            message,
            services,
            incoming_text=transcript,
            transcript_text=transcript,
        )

    @router.message(F.audio)
    async def audio_message(message: Message, bot: Bot) -> None:
        if message.chat is None or message.audio is None:
            return
        if not await _ensure_authenticated(message, services):
            return
        if not services.speech.enabled:
            await message.answer(
                "Голосовой ввод отключён. Пришлите задачу текстом или включите ASR в конфиге."
            )
            return

        suffix = Path(message.audio.file_name or "audio.bin").suffix or ".bin"
        transcript = await _transcribe_media(message, bot, services, suffix=suffix)
        if transcript is None:
            return
        await _process_task_input(
            message,
            services,
            incoming_text=transcript,
            transcript_text=transcript,
        )

    @router.message(F.text)
    async def text_message(message: Message) -> None:
        if message.chat is None or message.text is None:
            return

        snapshot = await services.sessions.get_snapshot(message.chat.id)
        active_chat_id = await services.sessions.get_active_chat_id()
        if active_chat_id and active_chat_id != message.chat.id and not snapshot.is_authenticated:
            await message.answer(
                "Помощник уже авторизован в другом чате. Сначала выполните /logout там."
            )
            return

        if not snapshot.is_authenticated:
            if snapshot.auth_state != AWAITING_PASSWORD:
                await message.answer("Для входа отправьте /start.")
                return
            if message.text.strip() != services.settings.app_password:
                await message.answer("Неверный пароль, попробуйте снова.")
                return

            await services.sessions.authenticate(message.chat.id)
            await message.answer(
                "Добро пожаловать. Пришлите задачу текстом или голосовым сообщением."
            )
            return

        await _process_task_input(message, services, incoming_text=message.text)

    @router.message()
    async def fallback_message(message: Message) -> None:
        if message.chat is None:
            return

        snapshot = await services.sessions.get_snapshot(message.chat.id)
        if snapshot.is_authenticated:
            await message.answer(
                "Поддерживаются текстовые, voice и audio сообщения. "
                "Если нужно сбросить текущий контекст, используйте /reset."
            )
            return

        await message.answer("Для входа отправьте /start. Справка доступна по /help.")

    dispatcher.include_router(router)
    return dispatcher


async def _process_task_input(
    message: Message,
    services: AppServices,
    *,
    incoming_text: str,
    transcript_text: str | None = None,
) -> None:
    if message.chat is None:
        return

    snapshot = await services.sessions.get_snapshot(message.chat.id)
    previous_session = (
        snapshot
        if snapshot.dialog_state in {AWAITING_CONFIRMATION, AWAITING_CLARIFICATION}
        and snapshot.has_pending_context
        else None
    )
    raw_input, merged_transcript = services.drafts.compose_input(
        incoming_text,
        transcript_text=transcript_text,
        previous_session=previous_session,
    )

    try:
        draft = await services.drafts.build_draft(
            incoming_text,
            transcript_text=transcript_text,
            previous_session=previous_session,
        )
    except DraftClarificationError as exc:
        await services.sessions.save_pending_context(
            message.chat.id,
            pending_input=raw_input,
            pending_transcript_text=merged_transcript,
        )
        await message.answer(str(exc))
        return
    except ExternalServiceError as exc:
        logger.exception("External service error during draft processing")
        await message.answer(f"Не удалось обработать задачу: {exc}")
        return
    except Exception:
        logger.exception("Unexpected error during draft processing")
        await message.answer("Произошла ошибка при обработке задачи. Попробуйте ещё раз.")
        return

    await services.sessions.save_draft(message.chat.id, draft)
    await message.answer(
        build_confirmation_text(draft, services.settings.timezone),
        reply_markup=build_confirmation_keyboard(),
    )


async def _transcribe_media(
    message: Message,
    bot: Bot,
    services: AppServices,
    *,
    suffix: str,
) -> str | None:
    if message.chat is None:
        return None

    media = message.voice or message.audio
    if media is None:
        return None

    services.settings.audio_storage_dir.mkdir(parents=True, exist_ok=True)
    destination = services.settings.audio_storage_dir / f"{uuid4()}{suffix}"

    try:
        await bot.download(media, destination=destination)
        transcript = await services.speech.transcribe(destination)
    except ExternalServiceError as exc:
        await message.answer(f"Не удалось распознать голосовое сообщение: {exc}")
        return None
    except Exception:
        logger.exception("Voice transcription failed")
        await message.answer("Не удалось обработать аудио. Попробуйте прислать текст.")
        return None
    finally:
        if destination.exists():
            destination.unlink(missing_ok=True)

    await message.answer(f"Распознал текст:\n{transcript}")
    return transcript


async def _ensure_authenticated(message: Message, services: AppServices) -> bool:
    if message.chat is None:
        return False

    snapshot = await services.sessions.get_snapshot(message.chat.id)
    if snapshot.is_authenticated:
        return True

    await message.answer("Сначала выполните /start и войдите по паролю.")
    return False


async def _ensure_authenticated_callback(
    callback: CallbackQuery,
    services: AppServices,
) -> bool:
    if callback.message is None or callback.message.chat is None:
        return False

    snapshot = await services.sessions.get_snapshot(callback.message.chat.id)
    if snapshot.is_authenticated:
        return True

    await callback.answer("Сначала выполните /start и войдите по паролю.", show_alert=True)
    return False
