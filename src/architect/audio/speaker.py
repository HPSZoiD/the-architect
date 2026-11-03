"""Sentence-level streaming playback (P2-T6, P2-T8)."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable

from architect.audio.io import AudioOutput
from architect.audio.tts import TextToSpeech
from architect.audio.types import AudioClip
from architect.core.logging_setup import get_logger

_END = object()


class SentenceSpeaker:
    """Consumes sentences, synthesizes them, and plays audio while staying stoppable."""

    def __init__(
        self,
        tts: TextToSpeech,
        output: AudioOutput,
        *,
        on_first_audio: Callable[[], None] | None = None,
    ) -> None:
        self.tts = tts
        self.output = output
        self._on_first_audio = on_first_audio
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._first_audio = False
        self._stopped = False
        self._logger = get_logger("audio.speaker")

    @property
    def started_speaking(self) -> bool:
        return self._first_audio

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="sentence-speaker")

    def push(self, sentence: str) -> None:
        text = sentence.strip()
        if text and not self._stopped:
            self._queue.put_nowait(text)

    def close(self) -> None:
        if not self._stopped:
            self._queue.put_nowait(None)

    async def wait(self) -> None:
        if self._task is None:
            return
        with contextlib.suppress(asyncio.CancelledError):
            await self._task

    async def stop(self) -> None:
        self._stopped = True
        with contextlib.suppress(Exception):
            self.output.stop()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        while True:
            sentence = await self._queue.get()
            if sentence is None:
                return
            if self._stopped:
                return
            await self._say(sentence)

    async def _say(self, sentence: str) -> None:
        loop = asyncio.get_running_loop()
        clips: asyncio.Queue[object] = asyncio.Queue()

        def produce() -> None:
            try:
                for clip in self.tts.synthesize(sentence):
                    loop.call_soon_threadsafe(clips.put_nowait, clip)
            except BaseException as exc:
                loop.call_soon_threadsafe(clips.put_nowait, exc)
            finally:
                loop.call_soon_threadsafe(clips.put_nowait, _END)

        producer = asyncio.create_task(asyncio.to_thread(produce))
        try:
            while True:
                item = await clips.get()
                if item is _END:
                    return
                if isinstance(item, BaseException):
                    self._logger.warning(
                        "tts synthesis failed",
                        extra={"event": "tts_error", "detail": str(item)},
                    )
                    continue
                if self._stopped:
                    return
                clip = item
                assert isinstance(clip, AudioClip)
                if not self._first_audio:
                    self._first_audio = True
                    if self._on_first_audio is not None:
                        self._on_first_audio()
                await asyncio.to_thread(self.output.play, clip)
        finally:
            producer.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await producer
