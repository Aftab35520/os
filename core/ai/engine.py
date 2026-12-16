"""Central AION Intelligence Engine integrating Broker, Managers, HardwareMonitor, and ScreenObserver."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.ai.memory import AIMemoryStore
from core.ai.providers import LLMProvider, OllamaProvider
from core.ai.router import route_user_input
from core.automation.engine import TaskAutomationEngine
from core.broker.broker import PermissionBroker
from core.broker.models import CapabilityRequest, CapabilityResult
from core.hardware.models import HardwareOverride
from core.hardware.monitor import HardwareMonitor
from core.screen.observer import ScreenObserver
from managers.apps.manager import AppManager
from managers.files.manager import FileSystemManager
from managers.resources.manager import ResourceManager
from managers.settings.manager import SettingsManager


class AIONEngine:
    """Coordinates natural-language understanding, planning, security checks, and execution."""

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
        self.apps = AppManager(self.broker, db_path=self.broker.policy.raw.get("broker", {}).get("db_path", "/opt/aion/data/aion.db"))
        self.settings = SettingsManager(self.broker)
        self.screen = ScreenObserver(self.broker)
        self.tasks = TaskAutomationEngine(self.broker, db_path=self.broker.policy.raw.get("broker", {}).get("db_path", "/opt/aion/data/aion.db"))
        self.memory = AIMemoryStore()
        self.provider: LLMProvider = provider or OllamaProvider(monitor=self.monitor)

        self.broker.register("hardware.status", lambda _p: self.monitor.snapshot().model_dump())
        self.broker.register("hardware.override", self._handle_hardware_override, preview=lambda p: ("Update AI hardware inference override", p))

    def _handle_hardware_override(self, params: dict[str, Any]) -> dict[str, Any]:
        ov = HardwareOverride.model_validate(params)
        plan = self.monitor.set_override(ov)
        return {"override": ov.model_dump(), "active_plan": plan.model_dump()}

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
            return {
                "intent": "hardware_status",
                "reply": reply,
                "data": telemetry.model_dump(),
                "status": "ok",
            }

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
            return {
                "intent": intent.capability,
                "reply": reply,
                "status": res.status,
                "result": res.model_dump(),
            }

        if intent.kind == "multi_step" and intent.steps:
            task = self.tasks.create_plan(intent.summary, intent.steps)
            executed = self.tasks.run_task(task["task_id"])
            reply = self._format_multistep_reply(executed)
            self.memory.add_message("assistant", reply, intent="multi_step")
            return {
                "intent": "multi_step",
                "reply": reply,
                "status": executed["status"],
                "task": executed,
            }

        # General conversational reasoning via configured LLM provider (Ollama/Llama)
        plan = self.monitor.active_plan
        screen_ctx = self.screen.get_state()
        ollama_up = await self.provider.is_available()
        if ollama_up:
            models = await self.provider.list_models()
            if models and plan.selected_model not in models:
                # Use available pulled model while respecting memory safety
                plan = plan.model_copy(update={"selected_model": models[0]})
            if models:
                try:
                    sys_prompt = (
                        "You are AION, a secure AI-native Linux OS intelligence layer. "
                        f"Active desktop app: {screen_ctx.get('active_app')} ({screen_ctx.get('active_window')}). "
                        "Never claim root or arbitrary shell access."
                    )
                    llm_res = await self.provider.generate(
                        [
                            {"role": "system", "content": sys_prompt},
                            {"role": "user", "content": user_input},
                        ],
                        plan,
                    )
                    reply = llm_res["text"] or "Done."
                    self.memory.add_message("assistant", reply, intent="llm_chat")
                    return {"intent": "llm_chat", "reply": reply, "status": "ok", "llm": llm_res}
                except Exception as exc:
                    reply = f"Local LLM fallback active ({exc}). Try specific commands like checking RAM, organizing Downloads, searching files, or inspecting GPU hardware."
                    self.memory.add_message("assistant", reply, intent="llm_fallback")
                    return {"intent": "llm_fallback", "reply": reply, "status": "ok"}

        reply = (
            f"AION deterministic engine active (selected model: {plan.selected_model} via {plan.backend}; "
            "Ollama daemon is not currently running or has no pulled weights). "
            "I can still immediately handle file management, duplicate scans, resource diagnostics, app launching, settings, and hardware optimization."
        )
        self.memory.add_message("assistant", reply, intent="deterministic_fallback")
        return {"intent": "deterministic_fallback", "reply": reply, "status": "ok"}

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
            names = ", ".join(a["name"] for a in apps[:5])
            return f"Matching applications: {names}."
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
