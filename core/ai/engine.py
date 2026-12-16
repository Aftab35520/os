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
    """Coordinates natural-language/voice understanding, live UI awareness, broker checks, and execution."""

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
        self.screen.start_event_listener()
        self.tasks = TaskAutomationEngine(self.broker, db_path=db_path)
        self.memory = AIMemoryStore()
        self.voice = VoiceService()
        self.provider: LLMProvider = provider or OllamaProvider(monitor=self.monitor)

        self.broker.register("hardware.status", lambda _p: self.monitor.snapshot().model_dump())
        self.broker.register("hardware.override", self._handle_hardware_override)

    def _handle_hardware_override(self, params: dict[str, Any]) -> dict[str, Any]:
        ov = HardwareOverride.model_validate(params)
        plan = self.monitor.set_override(ov)
        return {"override": ov.model_dump(), "active_plan": plan.model_dump()}

    async def _pick_available_plan(self):
        plan = self.monitor.active_plan
        models = await self.provider.list_models()
        if models and plan.selected_model not in models:
            plan = plan.model_copy(update={"selected_model": models[0]})
        return plan, models

    def _build_llm_messages(self, user_input: str) -> list[dict[str, str]]:
        ui_ctx = self.screen.prompt_context_summary()
        sys_prompt = (
            "You are AION, a voice-first AI-native Linux OS intelligence layer. "
            f"Live Desktop UI State (from AT-SPI2 accessibility tree, no screenshots): {ui_ctx}. "
            "Be concise. Never claim root or arbitrary shell access."
        )
        return [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_input}]

    def _execute_capability_smart(self, cap: str, params: dict[str, Any], approval_token: str | None) -> CapabilityResult:
        res = self.broker.execute(
            CapabilityRequest(capability=cap, params=params, caller_id="aion-ai", approval_token=approval_token)
        )
        # If exact app_id wasn't found during app.launch, search installed apps and launch best match
        if cap == "app.launch" and res.status == "error" and params.get("app_id"):
            search_res = self.broker.execute(
                CapabilityRequest(capability="app.search", params={"query": params["app_id"]}, caller_id="aion-ai")
            )
            matches = search_res.data.get("apps", []) if search_res.status == "ok" else []
            if matches:
                return self.broker.execute(
                    CapabilityRequest(
                        capability="app.launch",
                        params={"app_id": matches[0]["id"]},
                        caller_id="aion-ai",
                        approval_token=approval_token,
                    )
                )
        return res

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
            res = self._execute_capability_smart(intent.capability, intent.params or {}, approval_token)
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
            "Say any command: open apps, create/organize files, click/type on UI buttons, check RAM/GPU, or change settings."
        )
        self.memory.add_message("assistant", reply, intent="deterministic_fallback")
        return {"intent": "deterministic_fallback", "reply": reply, "status": "ok"}

    async def stream_command(self, user_input: str, approval_token: str | None = None) -> AsyncIterator[str]:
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
            return f"High-risk confirmation required: {res.approval_ticket.summary}. Approve to proceed."
        if res.status == "error":
            return f"Operation failed: {res.message}"
        d = res.data
        if res.capability == "fs.search":
            return f"Found {d.get('count', 0)} matching file(s) for '{d.get('query', '')}'."
        if res.capability == "fs.duplicates":
            return f"Scanned '{d.get('path')}': found {d.get('group_count', 0)} duplicate file group(s)."
        if res.capability == "fs.organize_execute":
            return f"Organized {d.get('moved_count', 0)} file(s) in '{d.get('path')}' (reversible via undo)."
        if res.capability == "fs.large_files":
            files = d.get("files", [])
            if not files:
                return f"No files above threshold found in '{d.get('path')}'."
            top = ", ".join(f"{f['name']} ({round(f['size_bytes']/1024, 1)} KB)" for f in files[:3])
            return f"Largest files in '{d.get('path')}': {top}."
        if res.capability == "app.launch":
            return f"Launched {d.get('name', d.get('launched'))}."
        if res.capability == "app.list":
            return f"Discovered {d.get('count', 0)} applications."
        if res.capability == "screen.state":
            btns = ", ".join(b.get("name", "") for b in d.get("buttons", [])[:8] if b.get("name")) or "none"
            flds = ", ".join(f.get("name", "") for f in d.get("text_fields", [])[:5] if f.get("name")) or "none"
            return (
                f"Active: {d.get('active_app')} — '{d.get('active_window')}' (no screenshots). "
                f"Buttons: [{btns}]. Fields: [{flds}]. Text: {d.get('visible_text_summary', '')[:250]}"
            ).strip()
        if res.capability == "screen.interact":
            return f"Executed UI {d.get('action')} on '{d.get('target')}' ({d.get('executed_via')})."
        return f"{summary}: completed."

    @staticmethod
    def _format_multistep_reply(executed: dict[str, Any]) -> str:
        results = executed.get("results", [])
        if any(r["capability"] == "resource.processes" for r in results):
            snap = next((r["result"].get("data", {}) for r in results if r["capability"] == "resource.snapshot"), {})
            procs = next((r["result"].get("data", {}).get("processes", []) for r in results if r["capability"] == "resource.processes"), [])
            top_str = ", ".join(f"{p['name']} ({p['memory_mb']} MB)" for p in procs[:3])
            return (
                f"CPU: {snap.get('cpu_percent')}% | RAM: {snap.get('ram_used_mb')}/{snap.get('ram_total_mb')} MB "
                f"({snap.get('ram_percent')}%). Top memory consumers: {top_str}."
            )
        summary = "; ".join(f"{r['capability']}={r['result'].get('status')}" for r in results)
        return f"Workflow '{executed.get('title')}' ({executed.get('status')}): {summary}."
