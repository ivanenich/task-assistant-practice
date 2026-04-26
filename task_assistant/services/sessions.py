from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from task_assistant.models import UserSession
from task_assistant.schemas import DraftTask

AUTHENTICATED = "authenticated"
AWAITING_PASSWORD = "awaiting_password"
AWAITING_INPUT = "awaiting_input"
AWAITING_CONFIRMATION = "awaiting_confirmation"
AWAITING_CLARIFICATION = "awaiting_clarification"


@dataclass(frozen=True, slots=True)
class SessionSnapshot:
    chat_id: int
    auth_state: str
    dialog_state: str
    draft: DraftTask | None
    pending_input: str | None
    pending_transcript_text: str | None

    @property
    def is_authenticated(self) -> bool:
        return self.auth_state == AUTHENTICATED

    @property
    def has_pending_context(self) -> bool:
        return bool(self.draft or self.pending_input)


class SessionService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        timezone: ZoneInfo,
    ) -> None:
        self._session_factory = session_factory
        self._timezone = timezone

    async def get_snapshot(self, chat_id: int) -> SessionSnapshot:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            draft = (
                DraftTask.from_payload(json.loads(model.draft_payload))
                if model.draft_payload
                else None
            )
            return SessionSnapshot(
                chat_id=model.chat_id,
                auth_state=model.auth_state,
                dialog_state=model.dialog_state,
                draft=draft,
                pending_input=model.pending_input,
                pending_transcript_text=model.pending_transcript_text,
            )

    async def get_active_chat_id(self) -> int | None:
        async with self._session_factory() as session:
            statement = select(UserSession.chat_id).where(
                UserSession.auth_state == AUTHENTICATED
            )
            return await session.scalar(statement)

    async def start_login(self, chat_id: int) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.auth_state = AWAITING_PASSWORD
            model.dialog_state = AWAITING_PASSWORD
            model.draft_payload = None
            model.pending_input = None
            model.pending_transcript_text = None
            model.updated_at = self._now()
            await session.commit()

    async def authenticate(self, chat_id: int) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.auth_state = AUTHENTICATED
            model.dialog_state = AWAITING_INPUT
            model.draft_payload = None
            model.pending_input = None
            model.pending_transcript_text = None
            model.updated_at = self._now()
            await session.commit()

    async def logout(self, chat_id: int) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.auth_state = AWAITING_PASSWORD
            model.dialog_state = AWAITING_PASSWORD
            model.draft_payload = None
            model.pending_input = None
            model.pending_transcript_text = None
            model.updated_at = self._now()
            await session.commit()

    async def save_draft(self, chat_id: int, draft: DraftTask) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.dialog_state = AWAITING_CONFIRMATION
            model.draft_payload = json.dumps(draft.to_payload(), ensure_ascii=False)
            model.pending_input = None
            model.pending_transcript_text = None
            model.updated_at = self._now()
            await session.commit()

    async def save_pending_context(
        self,
        chat_id: int,
        *,
        pending_input: str,
        pending_transcript_text: str | None,
    ) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.dialog_state = AWAITING_CLARIFICATION
            model.draft_payload = None
            model.pending_input = pending_input
            model.pending_transcript_text = pending_transcript_text
            model.updated_at = self._now()
            await session.commit()

    async def clear_draft(self, chat_id: int, *, reset_dialog: bool = True) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.draft_payload = None
            model.pending_input = None
            model.pending_transcript_text = None
            if reset_dialog and model.auth_state == AUTHENTICATED:
                model.dialog_state = AWAITING_INPUT
            model.updated_at = self._now()
            await session.commit()

    async def set_dialog_state(self, chat_id: int, dialog_state: str) -> None:
        async with self._session_factory() as session:
            model = await self._get_or_create(session, chat_id)
            model.dialog_state = dialog_state
            model.updated_at = self._now()
            await session.commit()

    async def _get_or_create(self, session: AsyncSession, chat_id: int) -> UserSession:
        model = await session.get(UserSession, chat_id)
        if model is not None:
            return model

        model = UserSession(
            chat_id=chat_id,
            auth_state=AWAITING_PASSWORD,
            dialog_state=AWAITING_PASSWORD,
            draft_payload=None,
            pending_input=None,
            pending_transcript_text=None,
            updated_at=self._now(),
        )
        session.add(model)
        await session.flush()
        return model

    def _now(self) -> datetime:
        return datetime.now(self._timezone)
