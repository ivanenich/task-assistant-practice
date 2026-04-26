from __future__ import annotations

from zoneinfo import ZoneInfo

from task_assistant.formatting import build_task_email_preview, short_task_title
from task_assistant.schemas import DraftTask, MentionResolution
from task_assistant.services.deadlines import DeadlineParser
from task_assistant.services.employees import EmployeeDirectory
from task_assistant.services.errors import DeadlineParseError, DraftClarificationError
from task_assistant.services.gigachat import GigaChatTaskParser
from task_assistant.services.sessions import SessionSnapshot


class DraftService:
    def __init__(
        self,
        parser: GigaChatTaskParser,
        directory: EmployeeDirectory,
        deadline_parser: DeadlineParser,
        timezone: ZoneInfo,
    ) -> None:
        self._parser = parser
        self._directory = directory
        self._deadline_parser = deadline_parser
        self._timezone = timezone

    async def build_draft(
        self,
        incoming_text: str,
        *,
        transcript_text: str | None = None,
        previous_session: SessionSnapshot | None = None,
    ) -> DraftTask:
        raw_input, merged_transcript = self.compose_input(
            incoming_text,
            transcript_text=transcript_text,
            previous_session=previous_session,
        )
        extraction = await self._parser.parse_task(raw_input)

        missing_fields: list[str] = []
        if not extraction.assignee_mentions:
            missing_fields.append("адресата")
        if not extraction.task_text:
            missing_fields.append("формулировку задачи")
        if not extraction.deadline_text:
            missing_fields.append("срок")
        if missing_fields:
            raise DraftClarificationError(
                "Не хватает данных: " + ", ".join(missing_fields) + ". "
                "Пришлите уточнение."
            )

        resolution = self._directory.resolve_mentions(extraction.assignee_mentions)
        if resolution.unresolved_mentions or resolution.ambiguous_mentions:
            raise DraftClarificationError(self._build_resolution_message(resolution))

        try:
            deadline_at = self._deadline_parser.parse(extraction.deadline_text)
        except DeadlineParseError as exc:
            raise DraftClarificationError(str(exc)) from exc
        subject = f"Новая задача: {short_task_title(extraction.task_text, max_len=70)}"
        body_preview = build_task_email_preview(
            extraction.task_text,
            deadline_at,
            self._timezone,
        )

        return DraftTask(
            raw_input=raw_input,
            transcript_text=merged_transcript,
            task_text=extraction.task_text,
            deadline_text=extraction.deadline_text,
            deadline_at=deadline_at,
            assignee_mentions=extraction.assignee_mentions,
            recipients=resolution.resolved,
            email_subject=subject,
            email_body_preview=body_preview,
        )

    def compose_input(
        self,
        incoming_text: str,
        *,
        transcript_text: str | None = None,
        previous_session: SessionSnapshot | None = None,
    ) -> tuple[str, str | None]:
        return (
            self._merge_raw_input(previous_session, incoming_text),
            self._merge_transcript(previous_session, transcript_text),
        )

    @staticmethod
    def _merge_raw_input(
        previous_session: SessionSnapshot | None,
        incoming_text: str,
    ) -> str:
        if previous_session is None:
            return incoming_text.strip()

        base_input = previous_session.draft.raw_input if previous_session.draft else previous_session.pending_input
        if not base_input:
            return incoming_text.strip()
        return f"{base_input}\nУточнение: {incoming_text.strip()}".strip()

    @staticmethod
    def _merge_transcript(
        previous_session: SessionSnapshot | None,
        transcript_text: str | None,
    ) -> str | None:
        if previous_session is None:
            return transcript_text

        base_transcript = (
            previous_session.draft.transcript_text
            if previous_session.draft is not None
            else previous_session.pending_transcript_text
        )
        if base_transcript and transcript_text:
            return f"{base_transcript}\nУточнение (голос): {transcript_text}"
        return transcript_text or base_transcript

    @staticmethod
    def _build_resolution_message(resolution: MentionResolution) -> str:
        lines: list[str] = []
        if resolution.unresolved_mentions:
            joined = ", ".join(f"«{item}»" for item in resolution.unresolved_mentions)
            lines.append(f"Не нашёл адресатов: {joined}.")

        if resolution.ambiguous_mentions:
            for mention, candidates in resolution.ambiguous_mentions.items():
                names = ", ".join(candidate.full_name for candidate in candidates)
                lines.append(f"Нужно уточнить, кто имеется в виду под «{mention}»: {names}.")

        lines.append("Пришлите уточнение и укажите адресатов точнее.")
        return "\n".join(lines)
