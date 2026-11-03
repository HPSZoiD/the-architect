"""Voice loop: wake word, VAD, STT, TTS, and the session orchestrator.

Heavy backends (sounddevice, faster-whisper, kokoro, openwakeword) are imported
lazily inside their implementations so the text assistant works without the
optional audio extra installed.
"""

from architect.audio.io import (
    AudioInput,
    AudioOutput,
    SoundDeviceInput,
    SoundDeviceOutput,
    format_devices,
    list_devices,
    make_chime,
    resample,
)
from architect.audio.latency import (
    LatencyRecorder,
    LatencySummary,
    TurnTimings,
    format_summary,
    load_records,
    summarize,
)
from architect.audio.ptt import (
    EventPushToTalk,
    GlobalHotkeyPushToTalk,
    PushToTalk,
    PushToTalkError,
    StdinPushToTalk,
    build_push_to_talk,
    parse_hotkey,
)
from architect.audio.session import VoiceSession
from architect.audio.speaker import SentenceSpeaker
from architect.audio.state import VoiceState, VoiceStateMachine
from architect.audio.stt import (
    FasterWhisperSTT,
    SpeechToText,
    SpeechToTextError,
    is_hallucination,
)
from architect.audio.textnorm import SentenceBuffer, normalize_for_speech, split_sentences
from architect.audio.tts import KokoroTTS, TextToSpeech, TextToSpeechError
from architect.audio.types import (
    AudioBackendError,
    AudioClip,
    AudioError,
    AudioInputClosedError,
    Transcript,
)
from architect.audio.vad import VAD, EnergyVAD, UtteranceRecorder, UtteranceState
from architect.audio.wake import OpenWakeWordDetector, WakeWordDetector, WakeWordError

__all__ = [
    "VAD",
    "AudioBackendError",
    "AudioClip",
    "AudioError",
    "AudioInput",
    "AudioInputClosedError",
    "AudioOutput",
    "EnergyVAD",
    "EventPushToTalk",
    "FasterWhisperSTT",
    "GlobalHotkeyPushToTalk",
    "KokoroTTS",
    "LatencyRecorder",
    "LatencySummary",
    "OpenWakeWordDetector",
    "PushToTalk",
    "PushToTalkError",
    "SentenceBuffer",
    "SentenceSpeaker",
    "SoundDeviceInput",
    "SoundDeviceOutput",
    "SpeechToText",
    "SpeechToTextError",
    "StdinPushToTalk",
    "TextToSpeech",
    "TextToSpeechError",
    "Transcript",
    "TurnTimings",
    "UtteranceRecorder",
    "UtteranceState",
    "VoiceSession",
    "VoiceState",
    "VoiceStateMachine",
    "WakeWordDetector",
    "WakeWordError",
    "build_push_to_talk",
    "format_devices",
    "format_summary",
    "is_hallucination",
    "list_devices",
    "load_records",
    "make_chime",
    "normalize_for_speech",
    "parse_hotkey",
    "resample",
    "split_sentences",
    "summarize",
]
