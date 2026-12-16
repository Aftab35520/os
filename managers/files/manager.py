"""Policy-enforced AI File System Manager with search, duplicates, organize, and rollback."""

from __future__ import annotations

import hashlib
import os
import shutil
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from core.broker.broker import PermissionBroker
from core.broker.models import SecurityPolicyError

CATEGORIES: dict[str, set[str]] = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a"},
    "Archives": {".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar"},
    "Code": {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".yaml", ".yml", ".rs", ".go", ".c", ".cpp", ".h", ".html", ".css", ".sh"},
}
TEXT_PREVIEW_EXTS = {".txt", ".md", ".py", ".ts", ".tsx", ".js", ".json", ".yaml", ".yml", ".csv", ".log", ".html", ".css"}


def _categorize_ext(ext: str) -> str:
    low = ext.lower()
    for cat, exts in CATEGORIES.items():
        if low in exts:
            return cat
    return "Other"


class FileSystemManager:
    """Implements scoped file operations registered with the PermissionBroker."""

    def __init__(self, broker: PermissionBroker) -> None:
        self.broker = broker
        self.policy = broker.policy
        self._register_all()

    def _register_all(self) -> None:
        b = self.broker
        b.register("fs.list", self.list_dir)
        b.register("fs.search", self.search_files)
        b.register("fs.read_preview", self.read_preview)
        b.register("fs.mkdir", self.mkdir)
        b.register("fs.rename", self.rename)
        b.register("fs.copy", self.copy_file)
        b.register("fs.move", self.move_file, preview=self._preview_move)
        b.register("fs.delete", self.delete_file, preview=self._preview_delete)
        b.register("fs.duplicates", self.find_duplicates)
        b.register("fs.large_files", self.find_large_files)
        b.register("fs.storage_stats", self.storage_stats)
        b.register("fs.organize_plan", self.organize_plan)
        b.register("fs.organize_execute", self.organize_execute, preview=self._preview_organize)

    def _safe_dir(self, raw_path: str | None) -> Path:
        target = raw_path or str(self.policy.allowed_roots[0])
        resolved = self.policy.resolve_safe_path(target)
        if not resolved.exists() or not resolved.is_dir():
            raise FileNotFoundError(f"Directory does not exist: {resolved}")
        return resolved

    def list_dir(self, params: dict[str, Any]) -> dict[str, Any]:
        directory = self._safe_dir(params.get("path"))
        sort_by = params.get("sort_by", "name")
        items = []
        for entry in directory.iterdir():
            try:
                st = entry.stat(follow_symlinks=False)
                items.append(
                    {
                        "name": entry.name,
                        "path": str(entry),
                        "is_dir": entry.is_dir(),
                        "size_bytes": 0 if entry.is_dir() else st.st_size,
                        "modified": st.st_mtime,
                        "category": "Folder" if entry.is_dir() else _categorize_ext(entry.suffix),
                    }
                )
            except OSError:
                continue
        if sort_by == "size":
            items.sort(key=lambda x: (not x["is_dir"], -x["size_bytes"], x["name"].lower()))
        elif sort_by == "modified":
            items.sort(key=lambda x: (not x["is_dir"], -x["modified"]))
        else:
            items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
        return {
            "path": str(directory),
            "roots": [str(r) for r in self.policy.allowed_roots],
            "items": items,
            "count": len(items),
        }

    def search_files(self, params: dict[str, Any]) -> dict[str, Any]:
        query = str(params.get("query", "")).strip().lower()
        if not query:
            raise ValueError("Search query is required.")
        root = self._safe_dir(params.get("path")) if params.get("path") else None
        roots = [root] if root else [r for r in self.policy.allowed_roots if r.exists()]
        search_content = bool(params.get("search_content", False))
        matches = []
        for base in roots:
            for dirpath, _, filenames in os.walk(base, followlinks=False):
                for fname in filenames:
                    fpath = Path(dirpath) / fname
                    try:
                        resolved = self.policy.resolve_safe_path(str(fpath))
                    except SecurityPolicyError:
                        continue
                    matched = query in fname.lower()
                    snippet = ""
                    if not matched and search_content and resolved.suffix.lower() in TEXT_PREVIEW_EXTS:
                        try:
                            text = resolved.read_text(encoding="utf-8", errors="ignore")[:65536]
                            idx = text.lower().find(query)
                            if idx >= 0:
                                matched = True
                                start = max(0, idx - 40)
                                snippet = text[start : idx + 100].replace("\n", " ")
                        except OSError:
                            pass
                    if matched:
                        st = resolved.stat()
                        matches.append(
                            {
                                "name": resolved.name,
                                "path": str(resolved),
                                "size_bytes": st.st_size,
                                "modified": st.st_mtime,
                                "snippet": snippet,
                            }
                        )
                        if len(matches) >= 100:
                            break
        return {"query": query, "matches": matches, "count": len(matches)}

    def read_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        path = self.policy.resolve_safe_path(params.get("path"))
        if not path.is_file():
            raise FileNotFoundError("Target is not a regular file.")
        st = path.stat()
        preview_text = ""
        is_text = path.suffix.lower() in TEXT_PREVIEW_EXTS or st.st_size < 4096
        if is_text:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
                with os.fdopen(fd, "rb") as fh:
                    raw = fh.read(8192)
                if b"\x00" not in raw:
                    preview_text = raw.decode("utf-8", errors="replace")
            except OSError as exc:
                raise SecurityPolicyError("READ_FAILED", f"Cannot open file safely: {exc}") from exc
        return {
            "path": str(path),
            "name": path.name,
            "size_bytes": st.st_size,
            "category": _categorize_ext(path.suffix),
            "preview": preview_text,
        }

    def mkdir(self, params: dict[str, Any]) -> dict[str, Any]:
        target = self.policy.resolve_safe_path(params.get("path"))
        target.mkdir(parents=True, exist_ok=True)
        return {"created": str(target)}

    def rename(self, params: dict[str, Any]) -> dict[str, Any]:
        src = self.policy.resolve_safe_path(params.get("path"))
        new_name = str(params.get("new_name", "")).strip()
        if not new_name or "/" in new_name or "\\" in new_name or new_name in (".", ".."):
            raise ValueError("Invalid target filename.")
        dst = self.policy.resolve_safe_path(str(src.parent / new_name))
        shutil.move(str(src), str(dst))
        rb_id = self.broker.rollback.record_moves("fs.rename", [{"src": str(src), "dst": str(dst)}])
        return {"from": str(src), "to": str(dst), "_rollback_id": rb_id}

    def copy_file(self, params: dict[str, Any]) -> dict[str, Any]:
        src = self.policy.resolve_safe_path(params.get("src"))
        dst = self.policy.resolve_safe_path(params.get("dst"))
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return {"src": str(src), "dst": str(dst)}

    def _preview_move(self, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        src = self.policy.resolve_safe_path(params.get("src"))
        dst = self.policy.resolve_safe_path(params.get("dst"))
        return f"Move '{src.name}' to '{dst}'", {"src": str(src), "dst": str(dst)}

    def move_file(self, params: dict[str, Any]) -> dict[str, Any]:
        src = self.policy.resolve_safe_path(params.get("src"))
        dst = self.policy.resolve_safe_path(params.get("dst"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        rb_id = self.broker.rollback.record_moves("fs.move", [{"src": str(src), "dst": str(dst)}])
        return {"src": str(src), "dst": str(dst), "_rollback_id": rb_id}

    def _preview_delete(self, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        target = self.policy.resolve_safe_path(params.get("path"))
        return f"Move '{target.name}' to AION Trash (recoverable)", {"path": str(target), "mode": "trash"}

    def delete_file(self, params: dict[str, Any]) -> dict[str, Any]:
        target = self.policy.resolve_safe_path(params.get("path"))
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {target}")
        self.policy.trash_dir.mkdir(parents=True, exist_ok=True)
        trash_dst = self.policy.trash_dir / f"{int(time.time())}_{target.name}"
        shutil.move(str(target), str(trash_dst))
        rb_id = self.broker.rollback.record_moves("fs.delete", [{"src": str(target), "dst": str(trash_dst)}])
        return {"deleted": str(target), "trashed_to": str(trash_dst), "_rollback_id": rb_id}

    def find_duplicates(self, params: dict[str, Any]) -> dict[str, Any]:
        root = self._safe_dir(params.get("path"))
        by_size: dict[int, list[Path]] = defaultdict(list)
        for dirpath, _, filenames in os.walk(root, followlinks=False):
            for fname in filenames:
                p = Path(dirpath) / fname
                try:
                    resolved = self.policy.resolve_safe_path(str(p))
                    st = resolved.stat()
                    if st.st_size > 0:
                        by_size[st.st_size].append(resolved)
                except (SecurityPolicyError, OSError):
                    continue
        groups = []
        for size, paths in by_size.items():
            if len(paths) < 2:
                continue
            by_hash: dict[str, list[str]] = defaultdict(list)
            for p in paths:
                h = hashlib.sha256()
                with p.open("rb") as fh:
                    while chunk := fh.read(65536):
                        h.update(chunk)
                by_hash[h.hexdigest()].append(str(p))
            for digest, dup_paths in by_hash.items():
                if len(dup_paths) > 1:
                    groups.append({"sha256": digest, "size_bytes": size, "files": dup_paths})
        return {"path": str(root), "duplicate_groups": groups, "group_count": len(groups)}

    def find_large_files(self, params: dict[str, Any]) -> dict[str, Any]:
        root = self._safe_dir(params.get("path"))
        min_bytes = int(params.get("min_bytes", 1024 * 1024))
        limit = min(50, int(params.get("limit", 20)))
        found = []
        for dirpath, _, filenames in os.walk(root, followlinks=False):
            for fname in filenames:
                p = Path(dirpath) / fname
                try:
                    resolved = self.policy.resolve_safe_path(str(p))
                    st = resolved.stat()
                    if st.st_size >= min_bytes:
                        found.append({"name": resolved.name, "path": str(resolved), "size_bytes": st.st_size})
                except (SecurityPolicyError, OSError):
                    continue
        found.sort(key=lambda x: -x["size_bytes"])
        return {"path": str(root), "files": found[:limit]}

    def storage_stats(self, params: dict[str, Any]) -> dict[str, Any]:
        root = self._safe_dir(params.get("path"))
        cats: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "bytes": 0})
        total_bytes = 0
        total_files = 0
        for dirpath, _, filenames in os.walk(root, followlinks=False):
            for fname in filenames:
                p = Path(dirpath) / fname
                try:
                    resolved = self.policy.resolve_safe_path(str(p))
                    size = resolved.stat().st_size
                    cat = _categorize_ext(resolved.suffix)
                    cats[cat]["count"] += 1
                    cats[cat]["bytes"] += size
                    total_bytes += size
                    total_files += 1
                except (SecurityPolicyError, OSError):
                    continue
        return {"path": str(root), "total_files": total_files, "total_bytes": total_bytes, "categories": dict(cats)}

    def organize_plan(self, params: dict[str, Any]) -> dict[str, Any]:
        root = self._safe_dir(params.get("path"))
        moves = []
        for entry in root.iterdir():
            if entry.is_file():
                resolved = self.policy.resolve_safe_path(str(entry))
                cat = _categorize_ext(resolved.suffix)
                dst = self.policy.resolve_safe_path(str(root / cat / resolved.name))
                if resolved != dst:
                    moves.append({"src": str(resolved), "dst": str(dst), "category": cat})
        return {"path": str(root), "planned_moves": moves, "move_count": len(moves)}

    def _preview_organize(self, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        plan = self.organize_plan(params)
        return f"Organize {plan['move_count']} files in '{plan['path']}' into categorized subfolders", plan

    def organize_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        plan = self.organize_plan(params)
        executed = []
        for item in plan["planned_moves"]:
            src = self.policy.resolve_safe_path(item["src"])
            dst = self.policy.resolve_safe_path(item["dst"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            executed.append({"src": str(src), "dst": str(dst)})
        rb_id = self.broker.rollback.record_moves("fs.organize_execute", executed) if executed else None
        out: dict[str, Any] = {"path": plan["path"], "moved_count": len(executed), "moves": executed}
        if rb_id:
            out["_rollback_id"] = rb_id
        return out
