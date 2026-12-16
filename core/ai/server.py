"""FastAPI service exposing AION Desktop OS APIs (including SSE streaming & Voice) and SPA."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.ai.engine import AIONEngine
from core.broker.models import CapabilityRequest, SecurityPolicyError
from core.events.monitor import SystemEventMonitor
from core.hardware.models import HardwareOverride

app = FastAPI(title="AION OS Core", version="0.3.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

engine = AIONEngine()
event_monitor = SystemEventMonitor(engine.broker, engine.monitor, engine.screen)


class CommandBody(BaseModel):
    input: str
    approval_token: str | None = None


class ApprovalDecisionBody(BaseModel):
    approved: bool


class SimulateFailureBody(BaseModel):
    reason: str = "Simulated CUDA/ROCm device error"


class SettingUpdateBody(BaseModel):
    key: str
    value: Any
    approval_token: str | None = None


@app.get("/api/health")
async def health() -> dict[str, Any]:
    ollama_ok = await engine.provider.is_available()
    models = await engine.provider.list_models() if ollama_ok else []
    return {
        "status": "ok",
        "os": "AION",
        "ollama_connected": ollama_ok,
        "pulled_models": models,
        "active_model": engine.monitor.active_plan.selected_model,
        "execution_mode": engine.monitor.active_plan.execution_mode,
        "backend": engine.monitor.active_plan.backend,
    }


@app.post("/api/ai/command")
async def ai_command(body: CommandBody) -> dict[str, Any]:
    return await engine.process_command(body.input, approval_token=body.approval_token)


@app.post("/api/ai/stream")
async def ai_stream(body: CommandBody) -> StreamingResponse:
    return StreamingResponse(
        engine.stream_command(body.input, approval_token=body.approval_token),
        media_type="text/event-stream",
    )


@app.get("/api/ai/history")
def ai_history(limit: int = 30) -> dict[str, Any]:
    return {"messages": engine.memory.recent(limit=limit)}


@app.post("/api/voice/command")
async def voice_command(
    transcript: str | None = Form(default=None),
    audio: UploadFile | None = File(default=None),
    speak: bool = Form(default=True),
) -> dict[str, Any]:
    prefs = engine.settings.get_settings()["preferences"]
    if prefs.get("mic_privacy_muted", False):
        raise HTTPException(status_code=403, detail="Microphone privacy mute is active.")
    detected_lang = "en"
    text = (transcript or "").strip()
    if audio is not None:
        raw_bytes = await audio.read()
        stt = engine.voice.transcribe_wav_bytes(raw_bytes, mic_muted=False)
        text = stt["text"]
        detected_lang = stt["language"]
    elif text:
        detected_lang = engine.voice.detect_language_variant(text)
    if not text:
        raise HTTPException(status_code=400, detail="No speech transcript or audio detected.")

    res = await engine.process_command(text)
    tts = engine.voice.synthesize_wav(res.get("reply", "")) if speak else None
    return {"transcript": text, "language": detected_lang, "response": res, "tts": tts}


@app.post("/api/voice/interrupt")
def voice_interrupt() -> dict[str, Any]:
    return engine.voice.interrupt()


@app.post("/api/broker/execute")
def broker_execute(req: CapabilityRequest) -> dict[str, Any]:
    return engine.broker.execute(req).model_dump()


@app.get("/api/approvals")
def list_approvals() -> dict[str, Any]:
    return {"pending": [t.model_dump() for t in engine.broker.approvals.list_pending()]}


@app.post("/api/approvals/{token_id}/decide")
def decide_approval(token_id: str, body: ApprovalDecisionBody) -> dict[str, Any]:
    try:
        ticket = engine.broker.approvals.decide(token_id, body.approved)
        return {"ticket": ticket.model_dump()}
    except SecurityPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/rollback/{rollback_id}")
def execute_rollback(rollback_id: str) -> dict[str, Any]:
    return engine.broker.execute(
        CapabilityRequest(capability="fs.rollback", params={"rollback_id": rollback_id}, caller_id="aion-ui")
    ).model_dump()


@app.get("/api/events")
def get_events(limit: int = 30) -> dict[str, Any]:
    return event_monitor.get_events(limit=limit)


@app.get("/api/audit")
def get_audit(limit: int = 50) -> dict[str, Any]:
    return {"entries": engine.broker.audit.recent(limit=limit)}


@app.get("/api/hardware/status")
def hardware_status() -> dict[str, Any]:
    telemetry = engine.monitor.refresh()
    return {
        "profile": engine.monitor.profile.model_dump(),
        "telemetry": telemetry.model_dump(),
        "override": engine.monitor.optimizer.load_override().model_dump(),
        "catalog": [m.model_dump() for m in engine.monitor.optimizer.catalog],
    }


@app.post("/api/hardware/override")
def hardware_override(override: HardwareOverride) -> dict[str, Any]:
    plan = engine.monitor.set_override(override)
    return {"override": override.model_dump(), "active_plan": plan.model_dump()}


@app.post("/api/hardware/simulate-gpu-failure")
def simulate_gpu_failure(body: SimulateFailureBody) -> dict[str, Any]:
    plan = engine.monitor.report_gpu_failure(body.reason)
    return {"active_plan": plan.model_dump(), "fallback_active": engine.monitor.fallback_active}


@app.get("/api/resources")
def get_resources() -> dict[str, Any]:
    snap = engine.broker.execute(CapabilityRequest(capability="resource.snapshot")).data
    procs = engine.broker.execute(CapabilityRequest(capability="resource.processes", params={"limit": 12})).data
    hist = engine.broker.execute(CapabilityRequest(capability="resource.history")).data
    return {"snapshot": snap, "processes": procs.get("processes", []), "history": hist.get("samples", [])}


@app.get("/api/files")
def list_files(path: str | None = None, sort_by: str = "name") -> dict[str, Any]:
    res = engine.broker.execute(CapabilityRequest(capability="fs.list", params={"path": path, "sort_by": sort_by}))
    if res.status == "denied":
        raise HTTPException(status_code=403, detail=res.message)
    return res.data


@app.get("/api/files/stats")
def file_stats(path: str | None = None) -> dict[str, Any]:
    res = engine.broker.execute(CapabilityRequest(capability="fs.storage_stats", params={"path": path}))
    if res.status == "denied":
        raise HTTPException(status_code=403, detail=res.message)
    return res.data


@app.get("/api/apps")
def list_apps(query: str | None = None) -> dict[str, Any]:
    cap = "app.search" if query else "app.list"
    params = {"query": query} if query else {}
    return engine.broker.execute(CapabilityRequest(capability=cap, params=params)).data


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return engine.broker.execute(CapabilityRequest(capability="settings.get")).data


@app.post("/api/settings")
def update_setting(body: SettingUpdateBody) -> dict[str, Any]:
    return engine.broker.execute(
        CapabilityRequest(
            capability="settings.set",
            params={"key": body.key, "value": body.value},
            caller_id="aion-ui",
            approval_token=body.approval_token,
        )
    ).model_dump()


@app.get("/api/screen")
def get_screen() -> dict[str, Any]:
    return engine.broker.execute(CapabilityRequest(capability="screen.state")).data



class ScreenInteractBody(BaseModel):
    action: str = "click"
    element_name: str
    text: str = ""


class ScreenSnapshotBody(BaseModel):
    app_name: str
    window_title: str
    elements: list[dict[str, Any]]
    dialogs: list[str] = []


@app.post("/api/screen/interact")
def screen_interact(body: ScreenInteractBody) -> dict[str, Any]:
    return engine.broker.execute(
        CapabilityRequest(
            capability="screen.interact",
            params={"action": body.action, "element_name": body.element_name, "text": body.text},
            caller_id="aion-ui",
        )
    ).model_dump()


@app.post("/api/screen/snapshot")
def screen_snapshot(body: ScreenSnapshotBody) -> dict[str, Any]:
    return engine.screen.update_from_snapshot(
        body.app_name, body.window_title, body.elements, dialogs=body.dialogs
    )

@app.get("/api/tasks")
def list_tasks() -> dict[str, Any]:
    return {"tasks": engine.tasks.history()}


UI_DIST = Path("/opt/aion/desktop/ui/dist")
if UI_DIST.exists():
    assets_dir = UI_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        candidate = UI_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(UI_DIST / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("core.ai.server:app", host="127.0.0.1", port=8787, reload=False)
