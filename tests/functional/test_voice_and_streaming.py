import io
import math
import struct
import wave
import httpx
from fastapi.testclient import TestClient

from core.ai.server import app, engine
from core.broker.models import CapabilityRequest
from core.voice.service import VoiceService


def _make_silence_wav(seconds: float = 0.5, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = int(seconds * rate)
        wf.writeframes(struct.pack("<" + "h" * frames, *[int(200 * math.sin(i * 0.05)) for i in range(frames)]))
    return buf.getvalue()


def test_voice_language_detection_hinglish_and_privacy_mute():
    vs = VoiceService()
    assert vs.detect_language_variant("Downloads folder saaf karo", "en") == "hinglish"
    assert vs.detect_language_variant("Organize my downloads", "en") == "en"

    # Mic privacy mute enforcement via brokered SettingsManager
    req = engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "mic_privacy_muted", "value": True}))
    tok = req.approval_ticket.token_id
    engine.broker.approvals.decide(tok, True)
    engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "mic_privacy_muted", "value": True}, approval_token=tok))

    client = TestClient(app)
    r = client.post("/api/voice/command", data={"transcript": "Check RAM usage"})
    assert r.status_code == 403

    # Unmute and verify Hinglish voice command + interruptible TTS
    req2 = engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "mic_privacy_muted", "value": False}))
    tok2 = req2.approval_ticket.token_id
    engine.broker.approvals.decide(tok2, True)
    engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "mic_privacy_muted", "value": False}, approval_token=tok2))

    ok = client.post("/api/voice/command", data={"transcript": "RAM kitna use ho raha hai"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["language"] == "hinglish"
    assert "CPU:" in body["response"]["reply"]

    intr = client.post("/api/voice/interrupt")
    assert intr.status_code == 200
    assert intr.json()["interrupted"] is True


def test_whisper_wav_transcription_runs_end_to_end():
    vs = VoiceService()
    wav = _make_silence_wav()
    out = vs.transcribe_wav_bytes(wav, mic_muted=False)
    assert "text" in out and "language" in out


def test_live_ollama_and_sse_streaming_endpoint():
    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health["ollama_connected"] is True
    assert "qwen2.5:0.5b" in health["pulled_models"]

    with client.stream("POST", "/api/ai/stream", json={"input": "Say hello in 3 words"}) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
        assert "data: " in body
        assert '"type": "done"' in body
