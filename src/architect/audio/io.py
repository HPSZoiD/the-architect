"""Microphone capture and speaker playback behind interfaces (P2-T2).

The default implementations use `sounddevice`/PortAudio. Imports are lazy so
the rest of the assistant keeps working on machines without the audio extra.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
from abc import ABC, abstractmethod
from typing import Any

from architect.audio.types import AudioBackendError, AudioClip, AudioInputClosedError


class AudioInput(ABC):
    """A mono microphone stream consumed asynchronously."""

    sample_rate: int

    @abstractmethod
    async def start(self) -> None:
        """Open the microphone stream."""

    @abstractmethod
    async def read(self) -> AudioClip:
        """Return the next frame; raises :class:`AudioInputClosedError` when done."""

    @abstractmethod
    async def stop(self) -> None:
        """Close the stream and unblock any pending read."""


class AudioOutput(ABC):
    """A speaker sink. Methods are synchronous and called from worker threads."""

    @abstractmethod
    def play(self, clip: AudioClip) -> None:
        """Play a clip and return when it has finished (or was stopped)."""

    @abstractmethod
    def stop(self) -> None:
        """Stop playback immediately. Safe to call from any thread."""

    @abstractmethod
    def close(self) -> None:
        """Release the output device."""


class SoundDeviceInput(AudioInput):
    def __init__(
        self,
        *,
        device: int | None = None,
        sample_rate: int = 16000,
        frame_ms: int = 30,
        queue_max: int = 64,
    ) -> None:
        if frame_ms <= 0:
            raise ValueError("frame_ms must be positive")
        self.device = device
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self._frame_samples = max(1, int(sample_rate * frame_ms / 1000))
        self._queue: asyncio.Queue[AudioClip | None] = asyncio.Queue(maxsize=queue_max)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: Any = None
        self._closed = False

    async def start(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:  # pragma: no cover - depends on install extra
            raise AudioBackendError(
                "sounddevice is not installed. Install the audio extra: pip install -e '.[audio]'"
            ) from exc

        self._loop = asyncio.get_running_loop()
        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                device=self.device,
                channels=1,
                dtype="float32",
                blocksize=self._frame_samples,
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:
            raise AudioBackendError(f"Could not open the microphone: {exc}") from exc

    def _callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        del frames, time_info, status
        if self._closed or self._loop is None or self._loop.is_closed():
            return
        samples = indata[:, 0].copy()
        self._loop.call_soon_threadsafe(self._enqueue, AudioClip(samples, self.sample_rate))

    def _enqueue(self, clip: AudioClip) -> None:
        if self._closed:
            return
        if self._queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self._queue.get_nowait()
        self._queue.put_nowait(clip)

    async def read(self) -> AudioClip:
        clip = await self._queue.get()
        if clip is None or self._closed:
            raise AudioInputClosedError("microphone stream is closed")
        return clip

    async def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._stream is not None:
            with contextlib.suppress(Exception):
                self._stream.stop()
            with contextlib.suppress(Exception):
                self._stream.close()
            self._stream = None
        try:
            self._queue.put_nowait(None)
        except asyncio.QueueFull:
            with contextlib.suppress(asyncio.QueueEmpty):
                self._queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                self._queue.put_nowait(None)


class SoundDeviceOutput(AudioOutput):
    def __init__(self, *, device: int | None = None, sample_rate: int | None = None) -> None:
        self.device = device
        self.sample_rate = sample_rate
        self._closed = False

    def _target_rate(self) -> int | None:
        if self.sample_rate:
            return self.sample_rate
        try:
            import sounddevice as sd

            info = sd.query_devices(self.device, kind="output")
            rate = info.get("default_samplerate") if isinstance(info, dict) else None
            return int(rate) if rate else None
        except Exception:
            return None

    def play(self, clip: AudioClip) -> None:
        if self._closed:
            return
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:  # pragma: no cover - depends on install extra
            raise AudioBackendError(
                "sounddevice/numpy are not installed. Install the audio extra."
            ) from exc

        samples = np.asarray(clip.samples, dtype=np.float32)
        rate = clip.sample_rate
        target = self._target_rate()
        if target and target != rate:
            samples = resample(samples, rate, target)
            rate = target
        try:
            sd.play(samples, samplerate=rate, device=self.device)
            sd.wait()
        except Exception as exc:
            raise AudioBackendError(f"Could not play audio: {exc}") from exc

    def stop(self) -> None:
        with contextlib.suppress(Exception):
            import sounddevice as sd

            sd.stop()

    def close(self) -> None:
        self._closed = True
        self.stop()


def resample(samples: Any, source_rate: int, target_rate: int) -> Any:
    """Linear-interpolation resampler used to match the output device rate."""
    import numpy as np

    if source_rate == target_rate:
        return np.asarray(samples, dtype=np.float32)
    if source_rate <= 0 or target_rate <= 0:
        raise ValueError("sample rates must be positive")
    source = np.asarray(samples, dtype=np.float32)
    if source.size == 0:
        return source
    duration = source.size / float(source_rate)
    target_size = max(1, round(duration * target_rate))
    src_times = np.linspace(0.0, duration, num=source.size, endpoint=False)
    dst_times = np.linspace(0.0, duration, num=target_size, endpoint=False)
    return np.interp(dst_times, src_times, source).astype(np.float32)


def make_chime(*, sample_rate: int = 24000, duration_s: float = 0.18) -> AudioClip:
    """A short two-tone acknowledgement chime after the wake word."""
    import numpy as np

    total = max(1, int(sample_rate * duration_s))
    t = np.arange(total, dtype=np.float32) / sample_rate
    envelope = np.sin(np.pi * np.linspace(0.0, 1.0, total, dtype=np.float32)) ** 2
    tone = 0.18 * np.sin(2.0 * math.pi * 880.0 * t)
    tone += 0.12 * np.sin(2.0 * math.pi * 1320.0 * t)
    return AudioClip((tone * envelope).astype(np.float32), sample_rate)


def list_devices() -> list[dict[str, Any]]:
    """Return PortAudio devices as plain dictionaries."""
    try:
        import sounddevice as sd
    except ImportError as exc:  # pragma: no cover - depends on install extra
        raise AudioBackendError(
            "sounddevice is not installed. Install the audio extra: pip install -e '.[audio]'"
        ) from exc

    try:
        devices = list(sd.query_devices())
        default_in, default_out = sd.default.device
    except Exception as exc:
        raise AudioBackendError(f"Could not list audio devices: {exc}") from exc

    result: list[dict[str, Any]] = []
    for index, device in enumerate(devices):
        result.append(
            {
                "index": index,
                "name": str(device.get("name", "")),
                "inputs": int(device.get("max_input_channels", 0)),
                "outputs": int(device.get("max_output_channels", 0)),
                "default_samplerate": float(device.get("default_samplerate", 0.0)),
                "is_default_input": index == default_in,
                "is_default_output": index == default_out,
            }
        )
    return result


def format_devices(devices: list[dict[str, Any]]) -> str:
    if not devices:
        return "No audio devices found."
    lines = ["idx  in  out  rate    default  name"]
    for device in devices:
        markers = []
        if device.get("is_default_input"):
            markers.append("in")
        if device.get("is_default_output"):
            markers.append("out")
        lines.append(
            f"{device['index']:>3}  {device['inputs']:>2}  {device['outputs']:>3}  "
            f"{device['default_samplerate']:>6.0f}  {','.join(markers) or '-':<7}  "
            f"{device['name']}"
        )
    return "\n".join(lines)
