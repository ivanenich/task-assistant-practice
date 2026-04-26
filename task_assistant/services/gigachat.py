from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx

from task_assistant.config import Settings
from task_assistant.schemas import LLMExtraction
from task_assistant.services.employees import EmployeeDirectory
from task_assistant.services.errors import ExternalServiceError

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


class GigaChatTaskParser:
    def __init__(self, settings: Settings, directory: EmployeeDirectory) -> None:
        self._settings = settings
        self._directory = directory
        self._token: str | None = None
        self._token_expires_at: datetime | None = None
        self._token_lock = asyncio.Lock()

    async def parse_task(self, raw_text: str) -> LLMExtraction:
        token = await self._get_token()
        url = f"{self._settings.gigachat_base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {token}"}
        payload = {
            "model": self._settings.gigachat_model,
            "temperature": 0.1,
            "max_tokens": 400,
            "messages": [
                {"role": "system", "content": self._system_prompt()},
                {"role": "user", "content": raw_text},
            ],
        }

        async with httpx.AsyncClient(
            timeout=self._settings.gigachat_timeout_seconds,
            verify=self._settings.gigachat_verify_ssl,
        ) as client:
            response = await client.post(url, headers=headers, json=payload)
            if response.status_code == 401:
                self._token = None
                token = await self._get_token(force_refresh=True)
                headers["Authorization"] = f"Bearer {token}"
                response = await client.post(url, headers=headers, json=payload)

        if response.status_code >= 400:
            raise ExternalServiceError(
                f"GigaChat request failed with status {response.status_code}: "
                f"{response.text[:500]}"
            )

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ExternalServiceError("Unexpected GigaChat response format.") from exc

        data = self._extract_json_object(content)
        mentions = data.get("assignee_mentions") or []
        task_text = str(data.get("task_text") or "").strip()
        deadline_text = str(data.get("deadline_text") or "").strip()

        if not isinstance(mentions, list):
            raise ExternalServiceError("GigaChat returned invalid assignee list.")

        cleaned_mentions = [str(item).strip() for item in mentions if str(item).strip()]
        return LLMExtraction(
            assignee_mentions=cleaned_mentions,
            task_text=task_text,
            deadline_text=deadline_text,
        )

    async def _get_token(self, *, force_refresh: bool = False) -> str:
        async with self._token_lock:
            now = datetime.now(UTC)
            if (
                not force_refresh
                and self._token
                and self._token_expires_at
                and now < self._token_expires_at - timedelta(seconds=60)
            ):
                return self._token

            auth_headers = {
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
                "RqUID": str(uuid4()),
                "Authorization": f"Basic {self._settings.build_gigachat_authorization_key()}",
            }

            async with httpx.AsyncClient(
                timeout=self._settings.gigachat_timeout_seconds,
                verify=self._settings.gigachat_verify_ssl,
            ) as client:
                response = await client.post(
                    self._settings.gigachat_auth_url,
                    headers=auth_headers,
                    data={"scope": self._settings.gigachat_scope},
                )

            if response.status_code >= 400:
                raise ExternalServiceError(
                    f"GigaChat token request failed with status {response.status_code}: "
                    f"{response.text[:500]}"
                )

            data = response.json()
            token = data.get("access_token")
            expires_at = self._parse_expiry(data)
            if not token or expires_at is None:
                raise ExternalServiceError("GigaChat token response is missing fields.")

            self._token = token
            self._token_expires_at = expires_at
            return token

    def _system_prompt(self) -> str:
        employee_catalog = self._directory.prompt_catalog()
        return (
            "Ты помогаешь разобрать задачу руководителя для рассылки сотрудникам.\n"
            "Верни только JSON без Markdown и пояснений.\n"
            "Формат JSON:\n"
            "{\n"
            '  "assignee_mentions": ["строка"],\n'
            '  "task_text": "краткая формулировка задачи для сотрудника",\n'
            '  "deadline_text": "фрагмент про срок"\n'
            "}\n"
            "Правила:\n"
            "- assignee_mentions: список адресатов так, чтобы их можно было сопоставить "
            "со справочником сотрудников;\n"
            "- task_text: только суть работы без срока и без e-mail;\n"
            "- deadline_text: только дедлайн;\n"
            "- если данных не хватает, используй пустую строку или пустой список.\n"
            "Справочник сотрудников:\n"
            f"{employee_catalog}"
        )

    @staticmethod
    def _extract_json_object(content: str) -> dict[str, object]:
        match = _JSON_BLOCK_RE.search(content)
        raw_json = match.group(0) if match else content
        raw_json = raw_json.strip().strip("`")
        try:
            return json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ExternalServiceError(
                f"GigaChat returned non-JSON content: {content[:500]}"
            ) from exc

    @staticmethod
    def _parse_expiry(payload: dict[str, object]) -> datetime | None:
        raw = payload.get("expires_at") or payload.get("expiresAt") or payload.get("expires")
        if raw is None:
            return None
        if isinstance(raw, (int, float)):
            timestamp = float(raw)
            if timestamp > 10_000_000_000:
                timestamp /= 1000
            return datetime.fromtimestamp(timestamp, tz=UTC)
        if isinstance(raw, str):
            try:
                parsed = datetime.fromisoformat(raw)
            except ValueError:
                return None
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return None

