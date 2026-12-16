import io
import math
import struct
import wave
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

    # Low-risk settings.set now executes immediately without approval prompt
    r_mute = engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "mic_privacy_muted", "value": True}))
    assert r_mute.status == "ok"

    client = TestClient(app)
    r = client.post("/api/voice/command", data={"transcript": "Check RAM usage"})
    assert r.status_code == 403

    r_unmute = engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "mic_privacy_muted", "value": False}))
    assert r_unmute.status == "ok"

    ok = client.post("/api/voice/command", data={"transcript": "Hey AION RAM kitna use ho raha hai"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["language"] == "hinglish"
    assert "CPU:" in body["response"]["reply"]

    intr = client.post("/api/voice/interrupt")
    assert intr.status_code == 200
    assert intr.json()["interrupted"] is True


def test_voice_full_pc_and_no_screenshot_ui_control(isolated_engine):
    eng, docs, _, _ = isolated_engine
    import asyncio

    # Populate structured UI tree (zero screenshots)
    eng.screen.update_from_snapshot(
        "LibreOffice Writer",
        "Project_Proposal.odt",
        [
            {"id": "b1", "role": "push button", "name": "Save", "text": "Save"},
            {"id": "b2", "role": "push button", "name": "Export PDF", "text": "Export PDF"},
            {"id": "f1", "role": "text", "name": "Search", "text": ""},
            {"id": "l1", "role": "label", "name": "Body", "text": "AION Q4 architecture summary"},
        ],
    )

    # 1. Voice inspects current UI buttons & text without screenshots
    ui_res = asyncio.run(eng.process_command("Hey AION what buttons are visible on my screen?"))
    assert ui_res["status"] == "ok"
    assert "Save" in ui_res["reply"] and "Export PDF" in ui_res["reply"]
    assert ui_res["result"]["data"]["screenshot_used"] is False

    # 2. Voice clicks UI button & enters text directly (no confirmation nag)
    click_res = asyncio.run(eng.process_command("Hey AION click Save"))
    assert click_res["status"] == "ok"
    assert click_res["result"]["data"]["verified"] is True

    type_res = asyncio.run(eng.process_command("Hey AION type quarterly budget in Search"))
    assert type_res["status"] == "ok"
    assert type_res["result"]["data"]["value"] == "quarterly budget"

    # 3. Voice changes settings directly (no confirmation nag)
    theme_res = asyncio.run(eng.process_command("Hey AION switch to light mode"))
    assert theme_res["status"] == "ok"
    assert eng.settings.get_settings()["preferences"]["theme"] == "light"

    # 4. Multi-step voice command chaining (create folder + check RAM)
    chain_res = asyncio.run(eng.process_command("Hey AION create folder VoiceReports in Documents and check RAM usage"))
    assert chain_res["status"] == "completed"
    assert (docs / "VoiceReports").is_dir()

    # 5. High-risk command still requires approval
    del_target = docs / "temp.txt"
    del_target.write_text("hi", encoding="utf-8")
    del_res = asyncio.run(eng.process_command(f"Hey AION delete {del_target}"))
    assert del_res["status"] == "approval_required"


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
