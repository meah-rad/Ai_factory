"""The local publisher must not create resources while listing or on invalid input."""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def skill(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "skills/aifactory-deploy/scripts/deploy.py"
    if not path.is_file():
        pytest.skip("Local publishing Skill not mounted in this backend-only image")
    spec = importlib.util.spec_from_file_location("publisher", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("AIFACTORY_URL", "https://example.test")
    monkeypatch.setenv("AIFACTORY_TOKEN", "dummy")
    for key in ("AIFACTORY_TEAM_ID", "AIFACTORY_PROJECT_ID"):
        monkeypatch.delenv(key, raising=False)
    mod.request = Mock()
    return mod


def test_list_is_read_only(skill, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["deploy.py", "--list"])
    skill.request.side_effect = [
        {"user": {"id": "uid"}, "teams": [{"name": "Example", "id": "tid", "role": "owner"}]},
        {"items": [{"name": "Demo", "id": "pid"}]},
    ]
    assert skill.main() == 0
    output = capsys.readouterr().out
    assert all(value in output for value in ("uid", "tid", "pid")) and "dummy" not in output
    assert [c.args[2:] for c in skill.request.call_args_list] == [
        ("", "GET", "/auth/me"), ("tid", "GET", "/projects"),
    ]


def test_validate_before_create(skill, monkeypatch, tmp_path):
    args = ["deploy.py", str(tmp_path), "--new-team", "Example", "--new-project", "Demo"]
    monkeypatch.setattr(sys, "argv", args)
    (tmp_path / "bad.bin").write_bytes(b"\xff")
    with pytest.raises(skill.ApiError, match="UTF-8"):
        skill.main()
    monkeypatch.setenv("AIFACTORY_PROJECT_ID", "existing")
    with pytest.raises(SystemExit):
        skill.main()
    skill.request.assert_not_called()


@pytest.mark.parametrize("dirty", [True, False])
def test_first_publish_and_clean_rebuild(skill, monkeypatch, tmp_path, dirty):
    (tmp_path / "index.html").write_text("Hello")
    (tmp_path / ".secrets").mkdir()
    (tmp_path / ".secrets" / "config").write_text("ignored")
    monkeypatch.setattr(sys, "argv", ["deploy.py", str(tmp_path), "--new-team", "T", "--new-project", "P"])
    skill.request.side_effect = [
        {"id": "tid"}, {"id": "pid"}, {}, {}, {"dirty": dirty}, *([{}] if dirty else []),
        {"id": "bid"}, {"status": "succeeded", "tag": "demo:v1"}, None, {},
        {"id": "did"}, {"status": "deployed", "url": "http://localhost:14100"},
    ]
    assert skill.main() == 0
    calls = skill.request.call_args_list
    assert calls[0].args[2:] == ("", "POST", "/teams", {"name": "T"})
    assert calls[1].args[2:] == ("tid", "POST", "/projects", {"name": "P"})
    assert calls[3].args[4:] == ("/projects/pid/workspace/file", {"path": "index.html", "content": "Hello"})
    assert any(c.args[4].endswith("/git/commit") for c in calls) == dirty
    assert calls[-1].args[2:] == ("tid", "GET", "/deployments/did")


@pytest.mark.parametrize("reset", [True, False])
def test_migrate_host_only_when_requested(skill, monkeypatch, tmp_path, reset):
    (tmp_path / "index.html").write_text("Hello")
    args = ["deploy.py", str(tmp_path), "--team-id", "tid", "--project-id", "pid"]
    monkeypatch.setattr(sys, "argv", args + (["--auto-host"] if reset else []))
    skill.request.side_effect = [
        {}, {}, {"dirty": False}, {"id": "bid"}, {"status": "succeeded", "tag": "demo:v1"},
        {"app_host": "demo.apps.localhost", "env": {"TZ": "UTC"}}, {}, {"id": "did"},
        {"status": "deployed", "url": "https://app-123.example.net"},
    ]
    assert skill.main() == 0
    target = skill.request.call_args_list[-3].args[-1]
    assert target["env"] == {"TZ": "UTC"}
    assert target.get("app_host") == (None if reset else "demo.apps.localhost")
