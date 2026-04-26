from __future__ import annotations

import asyncio
from pathlib import Path

from task_assistant.config import Settings
from task_assistant.formatting import normalize_whitespace
from task_assistant.services.errors import ExternalServiceError


class SpeechRecognitionService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model = None

    @property
    def enabled(self) -> bool:
        return self._settings.enable_voice

    async def transcribe(self, audio_path: Path) -> str:
        if not self.enabled:
            raise ExternalServiceError("Голосовой ввод отключён в конфигурации.")

        text = await asyncio.to_thread(self._transcribe_blocking, audio_path)
        if not text:
            raise ExternalServiceError("Не удалось распознать голосовое сообщение.")
        return text

    def _transcribe_blocking(self, audio_path: Path) -> str:
        model = self._load_model()
        segments, _ = model.transcribe(
            str(audio_path),
            language="ru",
            beam_size=5,
            vad_filter=True,
        )
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        return normalize_whitespace(text)

    def _load_model(self):  # type: ignore[no-untyped-def]
        if self._model is not None:
            return self._model

        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ExternalServiceError(
                "faster-whisper is not installed. Install dependencies from requirements.txt."
            ) from exc

        self._model = WhisperModel(
            self._settings.asr_model_size,
            device=self._settings.asr_device,
            compute_type=self._settings.asr_compute_type,
        )
        return self._model
