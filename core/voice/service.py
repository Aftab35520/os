"""Whisper STT + Piper TTS voice interaction with English/Hindi/Hinglish and barge-in."""

from __future__ import annotations

import io
import re
import threading
import wave
from pathlib import Path
from typing import Any

import numpy as np

HINGLISH_MARKERS = re.compile(
    r"\b(karo|kholo|dhundo|batao|badhao|kam|band|chalu|mera|meri|mere|kya|hai|bhai|saaf|badi|sabhi)\b",
    re.IGNORECASE,
)


class VoiceService:
    """Lazy-loaded Whisper STT and Piper TTS service respecting microphone privacy."""

    def __init__(self, models_dir: str | Path = "/opt/aion/data/voice_models") -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._whisper: Any = None
        self._speaking_lock = threading.Lock()
        self._interrupted = threading.Event()
        self._active_utterance_id: str | None = None

    @staticmethod
    def detect_language_variant(text: str, whisper_lang: str = "en") -> str:
        if whisper_lang == "hi":
            return "hi"
        if HINGLISH_MARKERS.search(text):
            return "hinglish"
        return whisper_lang or "en"

    def _get_whisper(self) -> Any:
        if self._whisper is None:
            from faster_whisper import WhisperModel
            self._whisper = WhisperModel("tiny", device="cpu", compute_type="int8", download_root=str(self.models_dir))
        return self._whisper

    @staticmethod
    def _decode_pcm_wav(audio_bytes: bytes) -> np.ndarray:
        """Decode standard PCM WAV into 16kHz mono float32 ndarray (avoids PyAV version issues)."""
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if sampwidth != 2:
            raise ValueError("Only 16-bit PCM WAV is supported.")
        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            arr = arr.reshape(-1, channels).mean(axis=1)
        if rate != 16000 and len(arr) > 0:
            new_len = max(1, int(len(arr) * 16000 / rate))
            arr = np.interp(np.linspace(0, len(arr) - 1, new_len), np.arange(len(arr)), arr).astype(np.float32)
        return arr

    def transcribe_wav_bytes(self, audio_bytes: bytes, mic_muted: bool = False) -> dict[str, Any]:
        if mic_muted:
            raise PermissionError("Microphone privacy mute is active; voice capture refused.")
        if not audio_bytes:
            raise ValueError("Empty audio buffer.")
        audio_arr = self._decode_pcm_wav(audio_bytes)
        model = self._get_whisper()
        segments, info = model.transcribe(audio_arr, beam_size=1)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        lang = self.detect_language_variant(text, getattr(info, "language", "en"))
        return {"text": text, "language": lang, "duration": getattr(info, "duration", 0.0)}

    def interrupt(self) -> dict[str, Any]:
        """Interrupt active speech synthesis (barge-in)."""
        self._interrupted.set()
        prev = self._active_utterance_id
        self._active_utterance_id = None
        return {"interrupted": True, "previous_utterance": prev}

    def synthesize_wav(self, text: str, utterance_id: str = "utt-1") -> dict[str, Any]:
        """Synthesize reply via Piper ONNX if voice model present, else text metadata."""
        self._interrupted.clear()
        self._active_utterance_id = utterance_id
        onnx_files = sorted(self.models_dir.glob("*.onnx"))
        if onnx_files:
            try:
                import piper_tts
                voice = piper_tts.PiperVoice.load(str(onnx_files[0]))
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wav_out:
                    voice.synthesize_wav(text, wav_out)
                if self._interrupted.is_set():
                    return {"status": "interrupted", "engine": "piper", "bytes": 0}
                return {"status": "ok", "engine": "piper", "bytes": len(buf.getvalue()), "voice": onnx_files[0].name}
            except Exception as exc:
                return {"status": "fallback", "engine": "text", "reason": str(exc)}
        return {
            "status": "ok",
            "engine": "piper_ready_text_fallback",
            "text": text,
            "interrupted": self._interrupted.is_set(),
        }
