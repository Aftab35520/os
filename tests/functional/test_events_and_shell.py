from pathlib import Path
import py_compile
from fastapi.testclient import TestClient

from core.ai.server import app


def test_live_events_endpoint_aggregates_sources():
    client = TestClient(app)
    # Trigger a broker audit entry first
    client.get("/api/resources")
    res = client.get("/api/events?limit=20")
    assert res.status_code == 200
    body = res.json()
    assert "events" in body
    assert body["count"] >= 1
    sources = {e["source"] for e in body["events"]}
    assert "desktop" in sources or "broker" in sources


def test_shell_host_and_ui_dist_present():
    shell_py = Path("/opt/aion/desktop/shell-host/aion_shell.py")
    py_compile.compile(str(shell_py), doraise=True)
    assert Path("/opt/aion/desktop/ui/dist/index.html").is_file()
    assert Path("/opt/aion/desktop/compositor/autostart").is_file()
