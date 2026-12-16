from pathlib import Path
import pytest
import yaml

from core.ai.engine import AIONEngine
from managers.settings.manager import SettingsManager


@pytest.fixture
def isolated_engine(tmp_path: Path, monkeypatch):
    fake_home = tmp_path / "home"
    allowed_docs = fake_home / "Documents"
    allowed_dl = fake_home / "Downloads"
    trash_dir = tmp_path / "trash"
    allowed_docs.mkdir(parents=True)
    allowed_dl.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake_home))

    base_policy = yaml.safe_load(Path("/opt/aion/config/policy.yaml").read_text(encoding="utf-8"))
    base_policy["broker"]["db_path"] = str(tmp_path / "aion.db")
    base_policy["broker"]["audit_jsonl"] = str(tmp_path / "audit.jsonl")
    base_policy["security"]["allowed_roots"] = [str(allowed_docs), str(allowed_dl)]
    base_policy["security"]["trash_dir"] = str(trash_dir)

    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(yaml.safe_dump(base_policy), encoding="utf-8")

    engine = AIONEngine(policy_path=policy_file)
    engine.settings = SettingsManager(engine.broker, config_path=tmp_path / "settings.json")
    return engine, allowed_docs, allowed_dl, tmp_path
