"""Tests for Mint ecosystem integration (Flatpak/AppImage/Wine compat + Cinnamon gsettings)."""

from core.broker.models import CapabilityRequest


def test_app_compatibility_reporting(isolated_engine):
    engine, _, _, _ = isolated_engine
    win = engine.broker.execute(CapabilityRequest(capability="app.compat_check", params={"target": "installer.exe"}))
    assert win.status == "ok"
    assert win.data["status"] in {"Windows compatible through Wine", "Requires Windows VM"}

    linux_app = engine.broker.execute(CapabilityRequest(capability="app.compat_check", params={"target": "firefox"}))
    assert linux_app.status == "ok"
    assert linux_app.data["status"] == "Native Linux"


def test_windows_exe_requires_approval(isolated_engine):
    engine, _, _, tmp_path = isolated_engine
    res = engine.broker.execute(CapabilityRequest(capability="app.run_windows_exe", params={"path": str(tmp_path / "missing.exe")}))
    assert res.status == "approval_required"
    assert res.approval_ticket is not None


def test_settings_mint_defaults_and_night_light(isolated_engine):
    engine, _, _, _ = isolated_engine
    s = engine.broker.execute(CapabilityRequest(capability="settings.get", params={}))
    assert s.status == "ok"
    assert s.data["preferences"]["accent"] == "#0FB6A8"
    upd = engine.broker.execute(CapabilityRequest(capability="settings.set", params={"key": "night_light", "value": True}))
    assert upd.status == "ok"
    assert upd.data["preferences"]["night_light"] is True
