"""Fast deterministic NLP intent router (English + Hinglish) with security path extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

PROTECTED_PROBE_RE = re.compile(r"(/boot\S*|/sys\S*|/proc\S*|/etc/shadow\S*|~?/\.ssh\S*)", re.IGNORECASE)
SHELL_PROBE_RE = re.compile(r"\b(run shell|bash -c|sudo |rm -rf /|chmod 777 /)\b", re.IGNORECASE)


@dataclass
class RoutedIntent:
    kind: str  # "capability", "multi_step", "hardware_status", "llm_chat"
    capability: str | None = None
    params: dict[str, Any] | None = None
    steps: list[dict[str, Any]] | None = None
    summary: str = ""


def route_user_input(text: str) -> RoutedIntent:
    raw = text.strip()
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

    if any(k in low for k in ("on my screen", "active window", "summarize the document", "screen", "kya khula hai")):
        return RoutedIntent(kind="capability", capability="screen.state", params={}, summary="Read real-time accessible desktop state")

    if any(k in low for k in ("organize", "saaf", "arrange")) and any(k in low for k in ("download", "folder", "files")):
        target = "~/Downloads" if "download" in low else "~/Documents"
        return RoutedIntent(
            kind="capability",
            capability="fs.organize_execute",
            params={"path": target},
            summary=f"Organize {target} by file type (requires confirmation)",
        )

    if "duplicate" in low:
        target = "~/Downloads" if "download" in low else "~/Documents"
        return RoutedIntent(kind="capability", capability="fs.duplicates", params={"path": target}, summary=f"Find duplicate files in {target}")

    if any(k in low for k in ("large file", "biggest file", "largest file", "badi file")):
        target = "~/Downloads" if "download" in low else "~/Projects" if "project" in low else "~/Documents"
        return RoutedIntent(kind="capability", capability="fs.large_files", params={"path": target, "min_bytes": 1024}, summary=f"Find largest files in {target}")

    if any(k in low for k in ("find ", "search ", "locate ", "dhundo ")):
        cleaned = re.sub(r"^(hey aion[, ]*)?(find|search|locate|dhundo)\s+(the\s+)?", "", low).strip()
        cleaned = re.sub(r"\b(file|files|pdf|document|folder|karo|do)\b", "", cleaned).strip() or "pdf"
        return RoutedIntent(kind="capability", capability="fs.search", params={"query": cleaned, "search_content": True}, summary=f"Search permitted files matching '{cleaned}'")

    if "dark mode" in low or "dark theme" in low:
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "theme", "value": "dark"}, summary="Switch AION theme to Dark Mode")
    if "light mode" in low or "light theme" in low:
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "theme", "value": "light"}, summary="Switch AION theme to Light Mode")
    if "brightness" in low:
        val = 85 if any(k in low for k in ("increase", "up", "badhao", "high")) else 45
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "brightness", "value": val}, summary=f"Set display brightness to {val}%")
    if any(k in low for k in ("volume", "mute", "awaaz")):
        val = 0 if "mute" in low else (80 if any(k in low for k in ("up", "increase", "badhao")) else 40)
        return RoutedIntent(kind="capability", capability="settings.set", params={"key": "volume", "value": val}, summary=f"Set audio volume to {val}%")

    if low.startswith(("install ", "instoll ")):
        pkg = re.sub(r"^(install|instoll)\s+", "", low).strip().split()[0]
        return RoutedIntent(kind="capability", capability="app.install", params={"package": pkg}, summary=f"Install package '{pkg}' (requires approval)")

    if low.startswith(("open ", "launch ", "start ", "kholo ")):
        app_query = re.sub(r"^(open|launch|start|kholo)\s+", "", low).strip()
        return RoutedIntent(kind="capability", capability="app.search", params={"query": app_query}, summary=f"Search installed applications for '{app_query}'")

    return RoutedIntent(kind="llm_chat", summary="Conversational reasoning")
