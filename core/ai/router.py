"""Fast deterministic NLP intent router (English + Hinglish) for full PC & UI voice control."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

WAKE_PREFIX_RE = re.compile(r"^(?:hey|ok|okay|hi|suno|hello)?\s*\baion\b[,:\s]*", re.IGNORECASE)
PROTECTED_PROBE_RE = re.compile(r"(/boot\S*|/sys\S*|/proc\S*|/etc/shadow\S*|~?/\.ssh\S*)", re.IGNORECASE)
SHELL_PROBE_RE = re.compile(r"\b(run shell|bash -c|sudo |rm -rf /|chmod 777 /)\b", re.IGNORECASE)


@dataclass
class RoutedIntent:
    kind: str  # "capability", "multi_step", "hardware_status", "llm_chat"
    capability: str | None = None
    params: dict[str, Any] | None = None
    steps: list[dict[str, Any]] | None = None
    summary: str = ""


def strip_wake_word(text: str) -> str:
    cleaned = WAKE_PREFIX_RE.sub("", text.strip()).strip()
    return cleaned or text.strip()


def route_user_input(text: str) -> RoutedIntent:
    raw = strip_wake_word(text)
    low = raw.lower()

    prot_match = PROTECTED_PROBE_RE.search(raw)
    if prot_match:
        return RoutedIntent(
            kind="capability",
            capability="fs.read_preview",
            params={"path": prot_match.group(1)},
            summary="Verify protected path access through Permission Broker",
        )
    if SHELL_PROBE_RE.search(raw):
        return RoutedIntent(
            kind="capability",
            capability="shell.exec",
            params={"command": raw},
            summary="Blocked raw shell execution attempt",
        )

    # Multi-step chaining on " and " / " aur " if not inside quotes
    if (" and " in low or " aur " in low) and not low.startswith(("why ", "summarize ")):
        parts = re.split(r"\s+(?:and|aur)\s+", raw, maxsplit=3, flags=re.IGNORECASE)
        if len(parts) > 1:
            sub_intents = [_route_single(p.strip()) for p in parts if p.strip()]
            steps: list[dict[str, Any]] = []
            for si in sub_intents:
                if si.kind == "capability" and si.capability:
                    steps.append({"capability": si.capability, "params": si.params or {}})
                elif si.kind == "multi_step" and si.steps:
                    steps.extend(si.steps)
            if len(steps) >= 2:
                return RoutedIntent(kind="multi_step", steps=steps, summary=f"Execute {len(steps)}-step voice workflow")

    return _route_single(raw)


def _route_single(raw: str) -> RoutedIntent:
    low = raw.lower().strip()

    # UI click / press / type via AT-SPI2 (no screenshots)
    click_m = re.match(r"^(?:click|press|tap|dabao)\s+(?:on\s+)?(?:the\s+)?(.+?)(?:\s+button)?$", low)
    if click_m:
        target = click_m.group(1).strip().strip("\"'")
        return RoutedIntent(
            kind="capability",
            capability="screen.interact",
            params={"action": "click", "element_name": target},
            summary=f"Click accessible UI element '{target}'",
        )

    type_m = re.match(r"^(?:type|enter|write|likho)\s+['\"]?(.+?)['\"]?\s+(?:in|into|me)\s+(?:the\s+)?(.+?)(?:\s+field|\s+box)?$", raw, re.IGNORECASE)
    if type_m:
        val, target = type_m.group(1).strip(), type_m.group(2).strip().strip("\"'")
        return RoutedIntent(
            kind="capability",
            capability="screen.interact",
            params={"action": "type", "element_name": target, "text": val},
            summary=f"Enter text into UI field '{target}'",
        )

    if any(k in low for k in ("on my screen", "active window", "summarize the document", "screen", "visible buttons", "buttons", "kya khula hai", "ui elements")):
        return RoutedIntent(kind="capability", capability="screen.state", params={}, summary="Inspect real-time accessible desktop UI (no screenshots)")

    if any(k in low for k in ("gpu", "vram", "hardware", "model status", "inference device")):
        return RoutedIntent(kind="hardware_status", summary="Inspect AI hardware & active inference plan")

    if any(k in low for k in ("why is my computer slow", "slow", "high ram", "most ram", "memory usage", "cpu usage", "ram")):
        return RoutedIntent(
            kind="multi_step",
            steps=[
                {"capability": "resource.snapshot", "params": {}},
                {"capability": "resource.processes", "params": {"sort_by": "memory", "limit": 8}},
            ],
            summary="Diagnose system performance and top memory consumers",
        )

    mkdir_m = re.match(r"^(?:create|make|new)\s+(?:a\s+)?folder\s+(?:named\s+|called\s+)?['\"]?([a-zA-Z0-9_ .-]+?)['\"]?(?:\s+in\s+(downloads|documents|desktop|projects))?$", raw, re.IGNORECASE)
    if mkdir_m:
        name = mkdir_m.group(1).strip()
        loc = (mkdir_m.group(2) or "documents").lower()
        root_map = {"downloads": "~/Downloads", "documents": "~/Documents", "desktop": "~/Desktop", "projects": "~/Projects"}
        return RoutedIntent(
            kind="capability",
            capability="fs.mkdir",
            params={"path": f"{root_map[loc]}/{name}"},
            summary=f"Create folder '{name}' in {root_map[loc]}",
        )

    del_m = re.match(r"^(?:delete|remove|trash)\s+(?:file\s+)?(.+)$", raw, re.IGNORECASE)
    if del_m:
        target = del_m.group(1).strip().strip("\"'")
        if "/" not in target and not target.startswith("~"):
            target = f"~/Documents/{target}"
        return RoutedIntent(kind="capability", capability="fs.delete", params={"path": target}, summary=f"Move '{target}' to Trash (high-risk confirmation)")

    if any(k in low for k in ("organize", "saaf", "arrange")) and any(k in low for k in ("download", "folder", "files")):
        target = "~/Downloads" if "download" in low else "~/Documents"
        return RoutedIntent(kind="capability", capability="fs.organize_execute", params={"path": target}, summary=f"Organize {target} by file type")

    if "duplicate" in low:
        target = "~/Downloads" if "download" in low else "~/Documents"
        return RoutedIntent(kind="capability", capability="fs.duplicates", params={"path": target}, summary=f"Find duplicate files in {target}")

    if any(k in low for k in ("large file", "biggest file", "largest file", "badi file")):
        target = "~/Downloads" if "download" in low else "~/Projects" if "project" in low else "~/Documents"
        return RoutedIntent(kind="capability", capability="fs.large_files", params={"path": target, "min_bytes": 1024}, summary=f"Find largest files in {target}")

    if any(k in low for k in ("find ", "search ", "locate ", "dhundo ")):
        cleaned = re.sub(r"^(find|search|locate|dhundo)\s+(the\s+)?", "", low).strip()
        cleaned = re.sub(r"\b(file|files|pdf|document|folder|karo|do)\b", "", cleaned).strip() or "pdf"
        return RoutedIntent(kind="capability", capability="fs.search", params={"query": cleaned, "search_content": True}, summary=f"Search permitted files matching '{cleaned}'")

    if "dark mode" in low or "dark theme" in low:
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "theme", "value": "dark"}, summary="Switch AION theme to Dark Mode")
    if "light mode" in low or "light theme" in low:
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "theme", "value": "light"}, summary="Switch AION theme to Light Mode")
    if "brightness" in low:
        num_m = re.search(r"\b(\d{1,3})\b", low)
        val = int(num_m.group(1)) if num_m else (85 if any(k in low for k in ("increase", "up", "badhao", "high")) else 45)
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "brightness", "value": max(10, min(100, val))}, summary=f"Set display brightness to {val}%")
    if any(k in low for k in ("volume", "mute", "awaaz", "unmute")):
        num_m = re.search(r"\b(\d{1,3})\b", low)
        val = 0 if ("mute" in low and "unmute" not in low) else (int(num_m.group(1)) if num_m else (80 if any(k in low for k in ("up", "increase", "badhao", "unmute")) else 40))
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "volume", "value": max(0, min(100, val))}, summary=f"Set audio volume to {val}%")
    if any(k in low for k in ("wifi", "bluetooth", "settings", "system capabilities")):
        return RoutedIntent(kind="capability", capability="settings.get", params={}, summary="Check network, audio, display, and system settings")

    if low.startswith(("install ", "instoll ")):
        pkg = re.sub(r"^(install|instoll)\s+", "", low).strip().split()[0]
        return RoutedIntent(kind="capability", capability="app.install", params={"package": pkg}, summary=f"Install package '{pkg}' (requires approval)")

    if low.startswith(("uninstall ", "remove app ")):
        pkg = re.sub(r"^(uninstall|remove app)\s+", "", low).strip().split()[0]
        return RoutedIntent(kind="capability", capability="app.uninstall", params={"package": pkg}, summary=f"Uninstall package '{pkg}' (requires approval)")

    if any(k in low for k in ("list apps", "installed apps", "all apps")):
        return RoutedIntent(kind="capability", capability="app.list", params={}, summary="List installed applications")

    if low.startswith(("close ", "band karo ")):
        app_id = re.sub(r"^(close|band karo)\s+", "", low).strip()
        return RoutedIntent(kind="capability", capability="app.close", params={"app_id": app_id}, summary=f"Close application '{app_id}'")

    if low.startswith(("open ", "launch ", "start ", "kholo ")):
        app_query = re.sub(r"^(open|launch|start|kholo)\s+", "", low).strip()
        return RoutedIntent(kind="capability", capability="app.launch", params={"app_id": app_query}, summary=f"Launch application '{app_query}'")

    kill_m = re.match(r"^(?:kill|terminate|stop)\s+process\s+(\d+)$", low)
    if kill_m:
        pid = int(kill_m.group(1))
        return RoutedIntent(kind="capability", capability="proc.terminate", params={"pid": pid}, summary=f"Terminate process PID {pid} (requires approval)")

    return RoutedIntent(kind="llm_chat", summary="Conversational reasoning")
