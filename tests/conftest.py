from pathlib import Path
import pytest
import yaml

from core.ai.engine import AIONEngine


@pytest.fixture
def isolated_engine(tmp_path: Path):
    allowed_docs = tmp_path / "home" / "Documents"
    allowed_dl = tmp_path / "home" / "Downloads"
    trash_dir = tmp_path / "trash"
    allowed_docs.mkdir(parents=True)
    allowed_dl.mkdir(parents=True)

    base_policy = yaml.safe_load(Path("/opt/aion/config/policy.yaml").read_text(encoding="utf-8"))
    base_policy["broker"]["db_path"] = str(tmp_path / "aion.db")
    base_policy["broker"]["audit_jsonl"] = str(tmp_path / "audit.jsonl")
    base_policy["security"]["allowed_roots"] = [str(allowed_docs), str(allowed_dl)]
    base_policy["security"]["trash_dir"] = str(trash_dir)

    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(yaml.safe_dump(base_policy), encoding="utf-8")

    engine = AIONEngine(policy_path=policy_file)
    return engine, allowed_docs, allowed_dl, tmp_path
