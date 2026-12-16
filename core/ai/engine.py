"""Central AION Intelligence Engine integrating Broker, Managers, HardwareMonitor, Voice, and ScreenObserver."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, AsyncIterator

from core.ai.memory import AIMemoryStore
from core.ai.providers import LLMProvider, OllamaProvider
from core.ai.router import route_user_input
from core.automation.engine import TaskAutomationEngine
from core.broker.broker import PermissionBroker
from core.broker.models import CapabilityRequest, CapabilityResult
from core.hardware.models import HardwareOverride
from core.hardware.monitor import HardwareMonitor
from core.screen.observer import ScreenObserver
from core.voice.service import VoiceService
from managers.apps.manager import AppManager
from managers.files.manager import FileSystemManager
from managers.resources.manager import ResourceManager
from managers.settings.manager import SettingsManager


class AIONEngine:
    """Coordinates natural-language understanding, streaming, planning, security checks, and execution."""

    def __init__(
        self,
        policy_path: str | Path = "/opt/aion/config/policy.yaml",
        provider: LLMProvider | None = None,
        monitor: HardwareMonitor | None = None,
    ) -> None:
        self.broker = PermissionBroker(policy_path=policy_path)
        self.monitor = monitor or HardwareMonitor()
        self.files = FileSystemManager(self.broker)
        self.resources = ResourceManager(self.broker)
        db_path = self.broker.policy.raw.get("broker", {}).get("db_path", "/opt/aion/data/aion.db")
        self.apps = AppManager(self.broker, db_path=db_path)
        self.settings = SettingsManager(self.broker)
        self.screen = ScreenObserver(self.broker)
        self.tasks = TaskAutomationEngine(self.broker, db_path=db_path)
        self.memory = AIMemoryStore()
        self.voice = VoiceService()
        self.provider: LLMProvider = provider or OllamaProvider(monitor=self.monitor)

        self.broker.register("hardware.status", lambda _p: self.monitor.snapshot().model_dump())
        self.broker.register("hardware.override", self._handle_hardware_override, preview=lambda p: ("Update AI hardware inference override", p))

    def _handle_hardware_override(self, params: dict[str, Any]) -> dict[str, Any]:
        ov = HardwareOverride.model_validate(params)
        plan = self.monitor.set_override(ov)
        return {"override": ov.model_dump(), "active_plan": plan.model_dump()}

    async def _pick_available_plan(self):
        plan = self.monitor.active_plan
        models = await self.provider.list_models()
        if models and plan.selected_model not in models:
            # Prefer a pulled model matching current memory-safe plan
            plan = plan.model_copy(update={"selected_model": models[0]})
        return plan, models

    def _build_llm_messages(self, user_input: str) -> list[dict[str, str]]:
        screen_ctx = self.screen.get_state()
        sys_prompt = (
            "You are AION, a secure AI-native Linux OS intelligence layer. "
            f"Active desktop app: {screen_ctx.get('active_app')} ({screen_ctx.get('active_window')}). "
            "Be concise. Never claim root or arbitrary shell access."
        )
        return [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_input}]

    async def process_command(self, user_input: str, approval_token: str | None = None) -> dict[str, Any]:
        self.memory.add_message("user", user_input)
        intent = route_user_input(user_input)

        if intent.kind == "hardware_status":
            telemetry = self.monitor.refresh()
            plan = telemetry.active_plan
            reply = (
                f"Active AI model: {plan.selected_model} on {plan.execution_mode.upper()} ({plan.backend}). "
                f"System RAM: {telemetry.ram_used_mb}/{telemetry.ram_total_mb} MB ({telemetry.ram_percent:.1f}%). "
                f"{plan.reason}"
            )
            self.memory.add_message("assistant", reply, intent="hardware_status")
            return {"intent": "hardware_status", "reply": reply, "data": telemetry.model_dump(), "status": "ok"}

        if intent.kind == "capability" and intent.capability:
            res: CapabilityResult = self.broker.execute(
                CapabilityRequest(
                    capability=intent.capability,
                    params=intent.params or {},
                    caller_id="aion-ai",
                    approval_token=approval_token,
                )
            )
            reply = self._format_capability_reply(res, intent.summary)
            self.memory.add_message("assistant", reply, intent=intent.capability)
            return {"intent": intent.capability, "reply": reply, "status": res.status, "result": res.model_dump()}

        if intent.kind == "multi_step" and intent.steps:
            task = self.tasks.create_plan(intent.summary, intent.steps)
            executed = self.tasks.run_task(task["task_id"])
            reply = self._format_multistep_reply(executed)
            self.memory.add_message("assistant", reply, intent="multi_step")
            return {"intent": "multi_step", "reply": reply, "status": executed["status"], "task": executed}

        ollama_up = await self.provider.is_available()
        plan, models = await self._pick_available_plan() if ollama_up else (self.monitor.active_plan, [])
        if ollama_up and models:
            try:
                llm_res = await self.provider.generate(self._build_llm_messages(user_input), plan)
                reply = llm_res["text"] or "Done."
                self.memory.add_message("assistant", reply, intent="llm_chat")
                return {"intent": "llm_chat", "reply": reply, "status": "ok", "llm": llm_res}
            except Exception as exc:
                reply = f"Local LLM fallback active ({exc})."
                self.memory.add_message("assistant", reply, intent="llm_fallback")
                return {"intent": "llm_fallback", "reply": reply, "status": "ok"}

        reply = (
            f"AION deterministic engine active (selected model: {plan.selected_model} via {plan.backend}). "
            "Try asking about RAM, GPU status, organizing Downloads, duplicate files, apps, or settings."
        )
        self.memory.add_message("assistant", reply, intent="deterministic_fallback")
        return {"intent": "deterministic_fallback", "reply": reply, "status": "ok"}

    async def stream_command(self, user_input: str, approval_token: str | None = None) -> AsyncIterator[str]:
        """Yield SSE frames for real-time streaming responses in the Command Center."""
        intent = route_user_input(user_input)
        if intent.kind != "llm_chat":
            res = await self.process_command(user_input, approval_token=approval_token)
            yield f"data: {json.dumps({'type': 'meta', 'payload': res})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            return

        self.memory.add_message("user", user_input)
        ollama_up = await self.provider.is_available()
        plan, models = await self._pick_available_plan() if ollama_up else (self.monitor.active_plan, [])
        if ollama_up and models:
            full: list[str] = []
            try:
                async for delta in self.provider.stream_generate(self._build_llm_messages(user_input), plan):
                    full.append(delta)
                    yield f"data: {json.dumps({'type': 'token', 'delta': delta})}\n\n"
                reply = "".join(full).strip() or "Done."
                self.memory.add_message("assistant", reply, intent="llm_chat")
                yield f"data: {json.dumps({'type': 'done', 'model': plan.selected_model, 'backend': plan.backend})}\n\n"
                return
            except Exception as exc:
                msg = f"Local LLM fallback ({exc})."
                yield f"data: {json.dumps({'type': 'token', 'delta': msg})}\n\n"
                yield f"data: {json.dumps({'type': 'done'})}\n\n"
                return

        res = await self.process_command(user_input, approval_token=approval_token)
        yield f"data: {json.dumps({'type': 'meta', 'payload': res})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    @staticmethod
    def _format_capability_reply(res: CapabilityResult, summary: str) -> str:
        if res.status == "denied":
            return f"Blocked by AION Security Broker: {res.message}"
        if res.status == "approval_required" and res.approval_ticket:
            return f"Confirmation required: {res.approval_ticket.summary}. Approve in the AI Command Center to proceed."
        if res.status == "error":
            return f"Operation failed: {res.message}"
        d = res.data
        if res.capability == "fs.search":
            return f"Found {d.get('count', 0)} matching file(s) for '{d.get('query', '')}'."
        if res.capability == "fs.duplicates":
            return f"Scanned '{d.get('path')}': found {d.get('group_count', 0)} duplicate file group(s)."
        if res.capability == "fs.large_files":
            files = d.get("files", [])
            if not files:
                return f"No files above threshold found in '{d.get('path')}'."
            top = ", ".join(f"{f['name']} ({round(f['size_bytes']/1024, 1)} KB)" for f in files[:3])
            return f"Largest files in '{d.get('path')}': {top}."
        if res.capability == "app.search":
            apps = d.get("apps", [])
            if not apps:
                return f"No installed application matched '{d.get('query', '')}'."
            return "Matching applications: " + ", ".join(a["name"] for a in apps[:5]) + "."
        if res.capability == "screen.state":
            return f"Active window: {d.get('active_app')} — '{d.get('active_window')}'. {d.get('visible_text_summary', '')}".strip()
        return f"{summary}: completed."

    @staticmethod
    def _format_multistep_reply(executed: dict[str, Any]) -> str:
        results = executed.get("results", [])
        if len(results) >= 2:
            snap = results[0]["result"].get("data", {})
            procs = results[1]["result"].get("data", {}).get("processes", [])
            top_str = ", ".join(f"{p['name']} ({p['memory_mb']} MB)" for p in procs[:3])
            return (
                f"CPU: {snap.get('cpu_percent')}% | RAM: {snap.get('ram_used_mb')}/{snap.get('ram_total_mb')} MB "
                f"({snap.get('ram_percent')}%). Top memory consumers: {top_str}."
            )
        return f"Task '{executed.get('title')}' finished with status '{executed.get('status')}'."
