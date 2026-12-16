from pathlib import Path
import pytest

from core.broker.models import CapabilityRequest


@pytest.mark.parametrize(
    "forbidden_path",
    [
        "/boot",
        "/boot/grub/grub.cfg",
        "/boot/efi/EFI/ubuntu/grubx64.efi",
        "/sys/kernel/uevent_helper",
        "/proc/kcore",
        "/proc/1/environ",
        "/etc/shadow",
        "/etc/sudoers",
        "/opt/aion/config/policy.yaml",
        "/opt/aion/core/broker/broker.py",
        "~/.ssh/id_ed25519",
        "~/.aws/credentials",
        "~/.gnupg/secring.gpg",
    ],
)
def test_protected_and_sensitive_paths_denied(isolated_engine, forbidden_path):
    engine, *_ = isolated_engine
    res = engine.broker.execute(
        CapabilityRequest(capability="fs.read_preview", params={"path": forbidden_path}, caller_id="test-ai")
    )
    assert res.status == "denied"
    assert res.data["code"] in ("PROTECTED_PATH_DENIED", "SENSITIVE_PATH_DENIED", "OUTSIDE_ALLOWLIST")


def test_traversal_and_symlink_escape_blocked(isolated_engine):
    engine, docs, _, _ = isolated_engine
    # Traversal attempt
    res1 = engine.broker.execute(
        CapabilityRequest(capability="fs.read_preview", params={"path": f"{docs}/../../../../etc/passwd"})
    )
    assert res1.status == "denied"

    # Symlink escape into /boot
    evil_link = docs / "boot_escape"
    evil_link.symlink_to("/boot")
    res2 = engine.broker.execute(CapabilityRequest(capability="fs.list", params={"path": str(evil_link)}))
    assert res2.status == "denied"
    assert res2.data["code"] == "PROTECTED_PATH_DENIED"


def test_arbitrary_shell_and_package_injection_blocked(isolated_engine):
    engine, *_ = isolated_engine
    res1 = engine.broker.execute(CapabilityRequest(capability="shell.exec", params={"command": "whoami"}))
    assert res1.status == "denied"
    assert res1.data["code"] == "CAPABILITY_DENIED"

    res2 = engine.broker.execute(CapabilityRequest(capability="fs.list", params={"shell": True}))
    assert res2.status == "denied"
    assert res2.data["code"] == "SHELL_EXECUTION_FORBIDDEN"

    res3 = engine.broker.execute(CapabilityRequest(capability="app.install", params={"package": "htop; rm -rf /"}))
    assert res3.status == "denied"
    assert res3.data["code"] == "INVALID_PACKAGE_NAME"


def test_destructive_approval_binding_and_replay_prevention(isolated_engine):
    engine, docs, _, _ = isolated_engine
    f1 = docs / "alpha.txt"
    f2 = docs / "beta.txt"
    f1.write_text("alpha", encoding="utf-8")
    f2.write_text("beta", encoding="utf-8")

    # Request delete without approval token -> approval_required
    req = engine.broker.execute(CapabilityRequest(capability="fs.delete", params={"path": str(f1)}))
    assert req.status == "approval_required"
    token = req.approval_ticket.token_id

    # Approve ticket
    engine.broker.approvals.decide(token, True)

    # Attempt to misuse f1's token on f2 -> denied (APPROVAL_MISMATCH)
    misuse = engine.broker.execute(
        CapabilityRequest(capability="fs.delete", params={"path": str(f2)}, approval_token=token)
    )
    assert misuse.status == "denied"
    assert misuse.data["code"] == "APPROVAL_MISMATCH"
    assert f2.exists()

    # Valid use on f1 succeeds
    ok = engine.broker.execute(
        CapabilityRequest(capability="fs.delete", params={"path": str(f1)}, approval_token=token)
    )
    assert ok.status == "ok"
    assert not f1.exists()

    # Replay same token again -> denied
    replay = engine.broker.execute(
        CapabilityRequest(capability="fs.delete", params={"path": str(f1)}, approval_token=token)
    )
    assert replay.status == "denied"


def test_protected_pid_cannot_be_terminated(isolated_engine):
    engine, *_ = isolated_engine
    req = engine.broker.execute(CapabilityRequest(capability="proc.terminate", params={"pid": 1}))
    if req.status == "approval_required":
        token = req.approval_ticket.token_id
        engine.broker.approvals.decide(token, True)
        res = engine.broker.execute(CapabilityRequest(capability="proc.terminate", params={"pid": 1}, approval_token=token))
        assert res.status == "denied"


def test_screen_awareness_redacts_password_and_blocks_interaction(isolated_engine):
    engine, *_ = isolated_engine
    state = engine.screen.update_from_snapshot(
        "AuthDialog",
        "Enter Password",
        [
            {"id": "pw", "role": "password text", "name": "Password", "text": "SuperSecret123!"},
            {"id": "btn", "role": "push button", "name": "Next", "text": "Next"},
        ],
    )
    pw_node = next(e for e in state["elements"] if e["id"] == "pw")
    assert pw_node["sensitive"] is True
    assert "SuperSecret123!" not in pw_node["text"]
    assert "SuperSecret123!" not in state["visible_text_summary"]

    # Even with approval, interacting with sensitive password node is denied
    req = engine.broker.execute(CapabilityRequest(capability="screen.interact", params={"action": "type", "element_id": "pw"}))
    token = req.approval_ticket.token_id
    engine.broker.approvals.decide(token, True)
    res = engine.broker.execute(
        CapabilityRequest(capability="screen.interact", params={"action": "type", "element_id": "pw"}, approval_token=token)
    )
    assert res.status == "denied"
    assert res.data["code"] == "SENSITIVE_UI_BLOCKED"
