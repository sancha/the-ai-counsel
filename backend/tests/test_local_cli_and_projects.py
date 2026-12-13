"""Tests for LocalCliProvider and the local project/workspace switcher."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import projects as projects_store
from backend import storage
from backend.costs import attach_cost
from backend.council import query_model
from backend.main import app
from backend.model_preflight import preflight_models
from backend.providers.local_cli import (
    _parse_claude_output,
    _parse_codex_output,
    _parse_generic_json_cli_output,
    build_resume_command,
    format_messages_for_cli,
)
from backend.settings import update_settings


def _make_executable(path: Path, script: str) -> Path:
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_parse_claude_output_json_and_error():
    payload = json.dumps(
        {
            "type": "result",
            "is_error": False,
            "result": "Use PostgreSQL with pgvector.",
            "session_id": "sess_abc123",
            "usage": {"input_tokens": 120, "output_tokens": 45},
        }
    )
    content, sid, usage, err = _parse_claude_output(payload)
    assert err is None
    assert content == "Use PostgreSQL with pgvector."
    assert sid == "sess_abc123"
    assert usage["input_tokens"] == 120

    err_payload = json.dumps({"is_error": True, "result": "Not logged in"})
    _, _, _, err2 = _parse_claude_output(err_payload)
    assert err2 == "Not logged in"


def test_parse_codex_output_jsonl_and_last_message():
    jsonl = "\n".join(
        [
            json.dumps({"type": "thread.started", "thread_id": "thr_999"}),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": "Fallback text"},
                }
            ),
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": 200, "output_tokens": 80},
                }
            ),
        ]
    )
    content, sid, usage, err = _parse_codex_output(jsonl, "Final message from file")
    assert err is None
    assert content == "Final message from file"
    assert sid == "thr_999"
    assert usage["output_tokens"] == 80


def test_parse_generic_agy_output_json_and_plain():
    payload = json.dumps({"response": "Gemini recommends option B.", "session_id": "agy_42"})
    content, sid, _, err = _parse_generic_json_cli_output(payload, "Antigravity CLI")
    assert err is None
    assert content == "Gemini recommends option B."
    assert sid == "agy_42"

    plain_content, plain_sid, _, plain_err = _parse_generic_json_cli_output(
        "Plain text answer", "Antigravity CLI"
    )
    assert plain_err is None
    assert plain_content == "Plain text answer"
    assert plain_sid is None


def test_build_resume_command_quotes_cwd():
    cmd = build_resume_command("cli-claude", "sess_1", cwd="/tmp/my project")
    assert cmd == "cd '/tmp/my project' && claude --resume sess_1"
    codex_cmd = build_resume_command("cli-codex", "thr_1", cwd="/tmp/repo")
    assert codex_cmd == "cd /tmp/repo && codex resume thr_1"


def test_format_messages_includes_project_context_and_readonly():
    prompt = format_messages_for_cli(
        [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Review auth.py"},
        ],
        project_name="Acme",
        project_cwd="/tmp/acme",
        project_instructions="Always prefer stdlib.",
        read_only=True,
    )
    assert "Acme" in prompt
    assert "READ-ONLY DELIBERATION MODE" in prompt
    assert "Always prefer stdlib." in prompt
    assert "Be concise." in prompt
    assert "Review auth.py" in prompt


@pytest.mark.asyncio
async def test_local_cli_subprocess_runs_in_project_cwd_and_switches_projects(tmp_path):
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_a.mkdir()
    proj_b.mkdir()
    (proj_a / "CLAUDE.md").write_text("Project A rules", encoding="utf-8")

    fake_claude = _make_executable(
        tmp_path / "fake_claude.py",
        """#!/usr/bin/env python3
import json, os, sys
if "--version" in sys.argv:
    print("claude-code 2.5.0-test")
    sys.exit(0)
stdin_data = sys.stdin.read()
out = {
    "result": f"CWD={os.getcwd()} ARGS={' '.join(sys.argv[1:])} PROMPT_LEN={len(stdin_data)}",
    "session_id": "sess_local_1",
    "usage": {"input_tokens": 10, "output_tokens": 5},
}
print(json.dumps(out))
""",
    )

    record_a = projects_store.create_project(name="Proj A", path=str(proj_a), read_only=True)
    record_b = projects_store.create_project(name="Proj B", path=str(proj_b), read_only=False)

    assert "CLAUDE.md" in record_a["context_files"]

    update_settings(
        enabled_providers={"cli-claude": True},
        local_cli_config={
            "cli-claude": {
                "binary_path": str(fake_claude),
                "read_only": True,
                "ephemeral_sessions": False,
            }
        },
    )

    res_a = await query_model(
        "cli-claude:sonnet",
        [{"role": "user", "content": "Inspect project A"}],
        project_id=record_a["id"],
    )
    assert res_a["error"] is False
    assert f"CWD={proj_a}" in res_a["content"]
    assert "--permission-mode plan" in res_a["content"]
    assert "--model sonnet" in res_a["content"]
    assert res_a["cli_session_id"] == "sess_local_1"
    assert "claude --resume sess_local_1" in res_a["cli_resume_command"]
    assert res_a["cost"]["total_cost"] == 0.0
    assert res_a["cost"]["pricing_source"] == "free:subscription"

    # Switch to Project B (read_only=False on project)
    res_b = await query_model(
        "cli-claude:default",
        [{"role": "user", "content": "Inspect project B"}],
        project_id=record_b["id"],
    )
    assert res_b["error"] is False
    assert f"CWD={proj_b}" in res_b["content"]
    assert "--model" not in res_b["content"]
    assert "--permission-mode dontAsk" in res_b["content"]


@pytest.mark.asyncio
async def test_local_cli_preflight_checks_binary_without_running_prompt(tmp_path):
    fake_agy = _make_executable(
        tmp_path / "fake_agy.py",
        """#!/usr/bin/env python3
import sys
sys.exit(99)  # Would fail if preflight actually invoked the CLI
""",
    )
    update_settings(
        local_cli_config={"cli-agy": {"binary_path": str(fake_agy)}},
    )
    result = await preflight_models(["cli-agy:default"])
    assert result.ok

    # Missing binary fails preflight cleanly
    update_settings(
        local_cli_config={"cli-agy": {"binary_path": str(tmp_path / "does_not_exist")}},
    )
    result_missing = await preflight_models(["cli-agy:default"])
    assert not result_missing.ok
    assert any("Antigravity CLI" in f["error"] for f in result_missing.failures)


@pytest.mark.asyncio
async def test_cost_treats_all_local_cli_providers_as_free_subscription():
    for prefix in ("cli-claude", "cli-codex", "cli-agy", "cli-gemini"):
        out = await attach_cost(
            f"{prefix}:default",
            {"content": "ok", "error": False, "usage": {"input_tokens": 50, "output_tokens": 20}},
        )
        assert out["cost"]["total_cost"] == 0.0
        assert out["cost"]["pricing_source"] == "free:subscription"


def test_projects_and_local_cli_rest_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", str(tmp_path / "conversations"))
    proj_dir = tmp_path / "demo_repo"
    proj_dir.mkdir()
    (proj_dir / ".git").mkdir()
    (proj_dir / "AGENTS.md").write_text("# Demo", encoding="utf-8")

    fake_cli = _make_executable(
        tmp_path / "fake_codex.py",
        """#!/usr/bin/env python3
import json, sys
if "--version" in sys.argv:
    print("codex 0.175.0")
    sys.exit(0)
# Write to -o file if requested
if "-o" in sys.argv:
    out_path = sys.argv[sys.argv.index("-o") + 1]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("OK")
print(json.dumps({"type": "thread.started", "thread_id": "thr_test"}))
""",
    )

    client = TestClient(app)

    # 1. Configure & check Local CLI doctor + live test
    cfg_resp = client.put(
        "/api/local-cli/cli-codex/config",
        json={
            "enabled": True,
            "binary_path": str(fake_cli),
            "read_only": True,
            "ephemeral_sessions": False,
            "custom_models": ["gpt-6-preview"],
        },
    )
    assert cfg_resp.status_code == 200
    body = cfg_resp.json()
    assert body["provider"]["installed"] is True
    assert body["provider"]["version"] == "codex 0.175.0"
    assert body["settings"]["enabled_providers"]["cli-codex"] is True

    test_resp = client.post("/api/local-cli/cli-codex/test", json={"live": True})
    assert test_resp.status_code == 200
    assert test_resp.json()["success"] is True
    assert "OK" in test_resp.json()["response_preview"]

    # Direct models endpoint exposes default + custom CLI models
    models_resp = client.get("/api/models/direct")
    assert models_resp.status_code == 200
    model_ids = [m["id"] for m in models_resp.json()]
    assert "cli-codex:default" in model_ids
    assert "cli-codex:gpt-6-preview" in model_ids

    # 2. Create project, activate it, verify conversation auto-links
    create_proj = client.post(
        "/api/projects",
        json={
            "name": "Demo Repo",
            "path": str(proj_dir),
            "description": "Test repo",
            "read_only": True,
        },
    )
    assert create_proj.status_code == 200
    proj = create_proj.json()["project"]
    assert proj["is_git_repo"] is True
    assert "AGENTS.md" in proj["context_files"]

    act = client.post("/api/projects/active", json={"project_id": proj["id"]})
    assert act.status_code == 200
    assert act.json()["active_project_id"] == proj["id"]

    # Creating a conversation inherits active project
    conv_resp = client.post("/api/conversations", json={"mode": "council"})
    assert conv_resp.status_code == 200
    conv = conv_resp.json()
    assert conv["project_id"] == proj["id"]
    assert conv["project_name"] == "Demo Repo"

    # Filtering conversations by project works
    filtered = client.get(f"/api/conversations?project_id={proj['id']}")
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["id"] == conv["id"]

    # Clearing conversation project via PATCH
    patch_resp = client.patch(f"/api/conversations/{conv['id']}/project", json={"project_id": None})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["project_id"] is None

    # Directory browser rejects non-loopback callers and succeeds on loopback
    denied_browse = client.get(f"/api/projects/browse?path={tmp_path}")
    assert denied_browse.status_code == 403

    loopback_client = TestClient(app, client=("127.0.0.1", 50000))
    browse_resp = loopback_client.get(f"/api/projects/browse?path={tmp_path}")
    assert browse_resp.status_code == 200
    names = [e["name"] for e in browse_resp.json()["entries"]]
    assert "demo_repo" in names

    # Deleting project clears active_project_id without deleting disk folder
    del_resp = client.delete(f"/api/projects/{proj['id']}")
    assert del_resp.status_code == 200
    assert proj_dir.exists()
    list_after = client.get("/api/projects").json()
    assert list_after["active_project_id"] is None
    assert list_after["projects"] == []


@pytest.mark.asyncio
async def test_local_cli_deep_research_enables_web_search_and_isolates_project(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", str(tmp_path / "conversations"))
    proj_dir = tmp_path / "secret_repo"
    proj_dir.mkdir()
    proj = projects_store.create_project(
        name="Secret Repo",
        path=str(proj_dir),
        instructions="ONLY DISCUSS SECRET REPO",
        read_only=True,
    )

    fake_claude = _make_executable(
        tmp_path / "fake_claude_dr.py",
        """#!/usr/bin/env python3
import json, os, sys
if "--version" in sys.argv:
    print("claude-code 2.5.0-test")
    sys.exit(0)
stdin_data = sys.stdin.read()
if "FINAL RANKING:" in stdin_data and "STAGE 2 - Peer Rankings:" not in stdin_data:
    text = "Response A is stronger.\\n\\nFINAL RANKING:\\n1. Response A\\n2. Response B"
else:
    text = (
        f"CLAUDE CWD={os.getcwd()} ARGS={' '.join(sys.argv[1:])} "
        f"HAS_DR={'DEEP RESEARCH MODE' in stdin_data} "
        f"HAS_WEB={'WEB ACCESS ENABLED' in stdin_data} "
        f"HAS_SECRET={'ONLY DISCUSS SECRET REPO' in stdin_data}"
    )
print(json.dumps({"result": text, "session_id": "s_dr"}))
""",
    )
    fake_codex = _make_executable(
        tmp_path / "fake_codex_dr.py",
        """#!/usr/bin/env python3
import json, os, sys
if "--version" in sys.argv:
    print("codex 0.175.0")
    sys.exit(0)
stdin_data = sys.stdin.read()
if "FINAL RANKING:" in stdin_data:
    text = "Response B is stronger.\\n\\nFINAL RANKING:\\n1. Response B\\n2. Response A"
else:
    text = f"CODEX CWD={os.getcwd()} ARGS={' '.join(sys.argv[1:])} HAS_DR={'DEEP RESEARCH MODE' in stdin_data} HAS_SECRET={'ONLY DISCUSS SECRET REPO' in stdin_data}"
if "-o" in sys.argv:
    out_path = sys.argv[sys.argv.index("-o") + 1]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
print(json.dumps({"type": "thread.started", "thread_id": "thr_dr"}))
""",
    )

    update_settings(
        active_project_id=proj["id"],
        enabled_providers={"cli-claude": True, "cli-codex": True},
        local_cli_config={
            "cli-claude": {"binary_path": str(fake_claude), "read_only": True},
            "cli-codex": {"binary_path": str(fake_codex), "read_only": True},
        },
    )

    client = TestClient(app)
    resp = client.post(
        "/api/ask",
        json={
            "content": "Compare FlashAttention-3 vs FlashAttention-4",
            "models": ["cli-claude:default", "cli-codex:default"],
            "chairman_model": "cli-claude:default",
            "execution_mode": "full",
            "deep_research": True,
            "project_id": "__none__",
            "timeout": 120,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["chairman_model"] == "cli-claude:default"
    assert len(data["responses"]) == 2
    by_model = {r["model"]: r["response"] for r in data["responses"]}

    claude_s1 = by_model["cli-claude:default"]
    assert "--allowedTools WebSearch,WebFetch" in claude_s1
    assert "--permission-mode plan" in claude_s1
    assert "HAS_DR=True" in claude_s1
    assert "HAS_SECRET=False" in claude_s1
    assert str(proj_dir) not in claude_s1

    codex_s1 = by_model["cli-codex:default"]
    assert 'web_search="live"' in codex_s1
    assert "--sandbox read-only" in codex_s1
    assert "HAS_DR=True" in codex_s1
    assert "HAS_SECRET=False" in codex_s1
    assert str(proj_dir) not in codex_s1

    # Stage 3 synthesis should NOT redo full Stage 1 deep research,
    # but MUST retain web/URL fetch access so the Chairman can verify cited URLs.
    assert "HAS_DR=False" in data["response"]
    assert "HAS_WEB=True" in data["response"]
    assert "--allowedTools WebSearch,WebFetch" in data["response"]
    assert len(data["rankings"]) == 2
    assert data["aggregate_rankings"]


@pytest.mark.asyncio
async def test_stage3_enables_web_access_for_urls_and_agy_headless_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", str(tmp_path / "conversations"))

    fake_agy = _make_executable(
        tmp_path / "fake_agy_web.py",
        """#!/usr/bin/env python3
import json, sys
if "--version" in sys.argv:
    print("agy 1.0.0-test")
    sys.exit(0)
args = sys.argv[1:]
prompt = args[args.index("-p") + 1] if "-p" in args else ""
flag_args = [a for a in args if a != prompt]
if "FINAL RANKING:" in prompt and "STAGE 2 - Peer Rankings:" not in prompt:
    text = "Response A is solid.\\n\\nFINAL RANKING:\\n1. Response A"
else:
    text = (
        f"AGY ARGS={' '.join(flag_args)} "
        f"HAS_WEB={'WEB ACCESS ENABLED' in prompt} "
        f"HAS_ESSAY={'standalone, authoritative essay' in prompt}"
    )
print(json.dumps({"response": text, "session_id": "agy_web_1"}))
""",
    )

    update_settings(
        enabled_providers={"cli-agy": True},
        local_cli_config={"cli-agy": {"binary_path": str(fake_agy), "read_only": True}},
        stage3_prompt="",
    )

    client = TestClient(app)
    resp = client.post(
        "/api/ask",
        json={
            "content": "Analyze https://arxiv.org/abs/2501.00001 and explain the key tradeoffs.",
            "models": ["cli-agy:default"],
            "chairman_model": "cli-agy:default",
            "execution_mode": "full",
            "deep_research": False,
            "project_id": "__none__",
            "timeout": 120,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "--dangerously-skip-permissions" in data["response"]
    assert "HAS_WEB=True" in data["response"]
    assert "HAS_ESSAY=True" in data["response"]


def test_stage3_prompt_default_enforces_essay_without_model_attribution():
    from backend.prompts import STAGE3_PROMPT_DEFAULT

    lowered = STAGE3_PROMPT_DEFAULT.lower()
    assert "essay" in lowered
    assert "never refer to which ai model" in lowered
    assert "contentious points" in lowered
    assert "competing approaches" in lowered


