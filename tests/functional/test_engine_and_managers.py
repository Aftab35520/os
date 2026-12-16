import asyncio
from pathlib import Path
from fastapi.testclient import TestClient

from core.ai.server import app
from core.broker.models import CapabilityRequest


def test_file_organize_approval_and_rollback(isolated_engine):
    engine, docs, dl, _ = isolated_engine
    (dl / "report.pdf").write_bytes(b"%PDF-1.4 demo")
    (dl / "notes.txt").write_text("quarterly report summary", encoding="utf-8")
    (dl / "photo.png").write_bytes(b"PNGDATA")
    (dl / "dup1.txt").write_text("duplicate content", encoding="utf-8")
    (dl / "dup2.txt").write_text("duplicate content", encoding="utf-8")

    # Content search
    s = engine.broker.execute(CapabilityRequest(capability="fs.search", params={"query": "quarterly", "search_content": True}))
    assert s.status == "ok"
    assert s.data["count"] == 1

    # Duplicate detection
    dups = engine.broker.execute(CapabilityRequest(capability="fs.duplicates", params={"path": str(dl)}))
    assert dups.status == "ok"
    assert dups.data["group_count"] == 1

    # Organize requires approval
    req = engine.broker.execute(CapabilityRequest(capability="fs.organize_execute", params={"path": str(dl)}))
    assert req.status == "approval_required"
    token = req.approval_ticket.token_id
    engine.broker.approvals.decide(token, True)

    done = engine.broker.execute(CapabilityRequest(capability="fs.organize_execute", params={"path": str(dl)}, approval_token=token))
    assert done.status == "ok"
    assert (dl / "Documents" / "report.pdf").exists()
    assert (dl / "Images" / "photo.png").exists()
    assert done.rollback_id is not None

    # Rollback restores original layout
    rb = engine.broker.execute(CapabilityRequest(capability="fs.rollback", params={"rollback_id": done.rollback_id}))
    assert rb.status == "ok"
    assert (dl / "report.pdf").exists()
    assert (dl / "photo.png").exists()


def test_ai_command_routing_and_task_cancellation(isolated_engine):
    engine, *_ = isolated_engine
    res = asyncio.run(engine.process_command("Why is my computer slow?"))
    assert res["status"] == "completed"
    assert "CPU:" in res["reply"]

    task = engine.tasks.create_plan("Demo Plan", [{"capability": "resource.snapshot", "params": {}}])
    cancelled = engine.tasks.cancel_task(task["task_id"])
    assert cancelled["status"] == "cancelled"
    ran = engine.tasks.run_task(task["task_id"])
    assert ran["status"] == "cancelled"


def test_fastapi_endpoints_smoke():
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    hw = client.get("/api/hardware/status")
    assert hw.status_code == 200
    assert "active_plan" in hw.json()["telemetry"]
    assert client.get("/api/resources").status_code == 200
    assert client.get("/api/apps").status_code == 200
    assert client.get("/api/settings").status_code == 200
    assert client.get("/api/audit").status_code == 200
