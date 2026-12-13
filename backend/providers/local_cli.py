"""Local subscription CLI providers (Claude Code, OpenAI Codex, Antigravity, Gemini).

Runs your locally authenticated CLI tools as subprocesses — zero API keys required —
and automatically scopes each run to the active project directory (`cwd`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .base import LLMProvider

logger = logging.getLogger(__name__)

LOCAL_CLI_PROVIDER_IDS = ("cli-claude", "cli-codex", "cli-agy", "cli-gemini")

LOCAL_CLI_SPECS: Dict[str, Dict[str, Any]] = {
    "cli-claude": {
        "id": "cli-claude",
        "label": "Claude Code CLI",
        "provider_name": "Claude CLI",
        "short_tag": "Claude CLI",
        "default_binary": "claude",
        "install_hint": "npm install -g @anthropic-ai/claude-code && claude",
        "auth_hint": "Run 'claude' once in your terminal to sign in with your Claude Pro/Max subscription.",
        "auth_paths": ["~/.claude", "~/.claude.json"],
        "default_models": [
            {"id": "default", "name": "Claude (CLI Default)"},
            {"id": "opus", "name": "Claude Opus"},
            {"id": "sonnet", "name": "Claude Sonnet"},
            {"id": "haiku", "name": "Claude Haiku"},
        ],
    },
    "cli-codex": {
        "id": "cli-codex",
        "label": "OpenAI Codex CLI",
        "provider_name": "Codex CLI",
        "short_tag": "Codex CLI",
        "default_binary": "codex",
        "install_hint": "npm install -g @openai/codex && codex",
        "auth_hint": "Run 'codex' once in your terminal to sign in with your ChatGPT Plus/Pro subscription.",
        "auth_paths": ["~/.codex/auth.json", "~/.codex"],
        "default_models": [
            {"id": "default", "name": "Codex (CLI Default)"},
            {"id": "gpt-5.4", "name": "GPT-5.4"},
            {"id": "gpt-5.4-mini", "name": "GPT-5.4 Mini"},
            {"id": "o3", "name": "o3"},
            {"id": "o4-mini", "name": "o4 Mini"},
        ],
    },
    "cli-agy": {
        "id": "cli-agy",
        "label": "Antigravity CLI (Gemini)",
        "provider_name": "Antigravity CLI",
        "short_tag": "Antigravity CLI",
        "default_binary": "agy",
        "install_hint": "curl -fsSL https://antigravity.google/cli/install.sh | bash && agy",
        "auth_hint": "Run 'agy' once in your terminal to sign in with your Google account (Free / AI Pro / Ultra).",
        "auth_paths": ["~/.gemini/antigravity-cli", "~/.gemini"],
        "default_models": [
            {"id": "default", "name": "Antigravity (CLI Default)"},
            {"id": "gemini-3.1-pro-high", "name": "Gemini 3.1 Pro (High)"},
            {"id": "gemini-3.8-flash-high", "name": "Gemini 3.8 Flash (High)"},
        ],
    },
    "cli-gemini": {
        "id": "cli-gemini",
        "label": "Gemini CLI (Enterprise / API)",
        "provider_name": "Gemini CLI",
        "short_tag": "Gemini CLI",
        "default_binary": "gemini",
        "install_hint": "npm install -g @google/gemini-cli && gemini",
        "auth_hint": "For Gemini Code Assist Standard/Enterprise or API users (individuals should use Antigravity CLI 'agy').",
        "auth_paths": ["~/.gemini/oauth_creds.json", "~/.gemini"],
        "default_models": [
            {"id": "default", "name": "Gemini (CLI Default)"},
            {"id": "gemini-2.5-pro", "name": "Gemini 2.5 Pro"},
            {"id": "gemini-2.5-flash", "name": "Gemini 2.5 Flash"},
        ],
    },
}


def is_local_cli_provider(provider_name: str) -> bool:
    return provider_name in LOCAL_CLI_SPECS


def _get_cli_config(provider_id: str) -> Dict[str, Any]:
    from ..settings import get_settings

    settings = get_settings()
    all_cfg = getattr(settings, "local_cli_config", None) or {}
    raw = all_cfg.get(provider_id) if isinstance(all_cfg, dict) else {}
    return raw if isinstance(raw, dict) else {}


def resolve_cli_binary(provider_id: str) -> Optional[str]:
    """Return the executable path for a CLI provider, or None if not installed."""
    spec = LOCAL_CLI_SPECS.get(provider_id)
    if not spec:
        return None
    cfg = _get_cli_config(provider_id)
    override = (cfg.get("binary_path") or "").strip()
    if override:
        expanded = os.path.expanduser(override)
        if os.path.isfile(expanded) and os.access(expanded, os.X_OK):
            return expanded
        return shutil.which(expanded)
    return shutil.which(spec["default_binary"])


def _has_auth_hint(provider_id: str) -> bool:
    spec = LOCAL_CLI_SPECS.get(provider_id) or {}
    for rel in spec.get("auth_paths") or []:
        p = Path(os.path.expanduser(rel))
        if p.exists():
            return True
    return False


def format_messages_for_cli(
    messages: List[Dict[str, str]],
    *,
    project_name: Optional[str] = None,
    project_cwd: Optional[str] = None,
    project_instructions: str = "",
    read_only: bool = True,
    deep_research: bool = False,
    allow_web_access: bool = False,
) -> str:
    """Serialize OpenAI-style chat messages into a single clean CLI prompt."""
    system_parts: List[str] = []
    convo_parts: List[str] = []

    for msg in messages:
        role = (msg.get("role") or "user").strip().lower()
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        elif role == "assistant":
            convo_parts.append(f"Assistant:\n{content}")
        else:
            convo_parts.append(f"User:\n{content}")

    sections: List[str] = []

    if project_cwd:
        workspace_note = (
            f"Workspace context: You are running inside local project "
            f"'{project_name or Path(project_cwd).name}' ({project_cwd}). "
            "You may inspect files in this workspace when helpful to answer accurately."
        )
        if read_only:
            workspace_note += (
                " READ-ONLY DELIBERATION MODE: Do NOT create, edit, delete, or modify any files, "
                "and do NOT run destructive or state-changing shell commands."
            )
        sections.append(workspace_note)
    elif (deep_research or allow_web_access) and read_only:
        sections.append(
            "READ-ONLY RESEARCH MODE: Do NOT create, edit, delete, or modify any local files, "
            "and do NOT run state-changing shell commands."
        )

    if deep_research:
        sections.append(
            "DEEP RESEARCH MODE: Actively use your web search and web fetch tools to gather "
            "primary sources (arXiv papers, official technical reports, documentation, benchmarks, "
            "and repositories). Cross-check claims, report concrete numbers and tradeoffs, and "
            "cite full HTTP(S) URLs inline and in a References list."
        )
    elif allow_web_access:
        sections.append(
            "WEB ACCESS ENABLED: You have web fetch and web search tools available. "
            "When URLs appear in the question or source reports and you need to inspect or verify "
            "them, fetch them directly rather than claiming you cannot access URLs."
        )

    if project_instructions.strip():
        sections.append(f"Project instructions:\n{project_instructions.strip()}")

    if system_parts:
        sections.append("System instructions:\n" + "\n\n".join(system_parts))

    if len(convo_parts) == 1 and convo_parts[0].startswith("User:\n"):
        sections.append(convo_parts[0][len("User:\n"):])
    elif convo_parts:
        sections.append("\n\n".join(convo_parts))

    return "\n\n---\n\n".join(sections).strip()


def build_resume_command(
    provider_id: str,
    session_id: Optional[str],
    cwd: Optional[str] = None,
) -> Optional[str]:
    """Build a copy-paste terminal command to continue a local CLI session."""
    if not session_id:
        return None
    safe_sid = shlex.quote(session_id)
    if provider_id == "cli-claude":
        cmd = f"claude --resume {safe_sid}"
    elif provider_id == "cli-codex":
        cmd = f"codex resume {safe_sid}"
    elif provider_id == "cli-agy":
        cmd = f"agy --resume {safe_sid}"
    elif provider_id == "cli-gemini":
        cmd = f"gemini --resume {safe_sid}"
    else:
        return None

    if cwd:
        return f"cd {shlex.quote(cwd)} && {cmd}"
    return cmd


def _parse_claude_output(stdout: str) -> Tuple[str, Optional[str], Optional[Dict[str, Any]], Optional[str]]:
    """Parse `claude -p --output-format json` stdout.

    Returns (content, session_id, usage, error_message).
    """
    text = (stdout or "").strip()
    if not text:
        return "", None, None, "Claude CLI returned empty output"
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text, None, None, None

    if isinstance(data, list):
        # Some CLI versions emit a list of event objects ending with type == "result"
        result_obj = next(
            (item for item in reversed(data) if isinstance(item, dict) and item.get("type") == "result"),
            None,
        )
        data = result_obj if isinstance(result_obj, dict) else (data[-1] if data else {})

    if not isinstance(data, dict):
        return text, None, None, None

    session_id = data.get("session_id")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
    if data.get("is_error"):
        err_msg = str(data.get("result") or data.get("error") or "Claude CLI reported an error")
        return "", session_id, usage, err_msg

    result_text = data.get("result")
    if isinstance(result_text, str):
        return result_text.strip(), session_id, usage, None
    return text, session_id, usage, None


def _parse_codex_output(
    stdout: str,
    last_message_text: str = "",
) -> Tuple[str, Optional[str], Optional[Dict[str, Any]], Optional[str]]:
    """Parse `codex exec --json` JSONL stdout + optional `-o` last-message file."""
    session_id: Optional[str] = None
    usage: Optional[Dict[str, Any]] = None
    agent_messages: List[str] = []
    error_message: Optional[str] = None

    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue

        if not session_id:
            sid = event.get("thread_id") or event.get("session_id")
            if isinstance(sid, str) and sid:
                session_id = sid

        etype = str(event.get("type") or "")
        if etype in ("error", "turn.failed"):
            err = event.get("error")
            if isinstance(err, dict):
                error_message = str(err.get("message") or err)
            elif isinstance(err, str):
                error_message = err
            elif event.get("message"):
                error_message = str(event["message"])

        if etype == "turn.completed" and isinstance(event.get("usage"), dict):
            usage = event["usage"]

        if etype in ("item.completed", "message.completed"):
            item = event.get("item") if isinstance(event.get("item"), dict) else event
            item_type = str(item.get("type") or "")
            if item_type in ("agent_message", "assistant_message", "message"):
                msg_text = item.get("text")
                if isinstance(msg_text, str) and msg_text.strip():
                    agent_messages.append(msg_text.strip())
                elif isinstance(item.get("content"), list):
                    parts = [
                        str(p.get("text") or "")
                        for p in item["content"]
                        if isinstance(p, dict) and p.get("text")
                    ]
                    joined = "".join(parts).strip()
                    if joined:
                        agent_messages.append(joined)

    content = (last_message_text or "").strip()
    if not content and agent_messages:
        content = agent_messages[-1]
    if not content and not error_message:
        # Plain text fallback when CLI didn't emit JSONL
        plain = (stdout or "").strip()
        if plain and not plain.startswith("{"):
            content = plain

    if not content and error_message:
        return "", session_id, usage, error_message
    if not content:
        return "", session_id, usage, "Codex CLI returned empty output"
    return content, session_id, usage, None


def _parse_generic_json_cli_output(
    stdout: str,
    provider_label: str,
) -> Tuple[str, Optional[str], Optional[Dict[str, Any]], Optional[str]]:
    """Parse `agy -p --output-format json` or `gemini -p --output-format json` stdout."""
    text = (stdout or "").strip()
    if not text:
        return "", None, None, f"{provider_label} returned empty output"

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Some builds emit trailing JSON on last line or plain text
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        parsed_last = None
        for ln in reversed(lines):
            if ln.startswith("{") and ln.endswith("}"):
                try:
                    parsed_last = json.loads(ln)
                    break
                except json.JSONDecodeError:
                    continue
        if not isinstance(parsed_last, dict):
            return text, None, None, None
        data = parsed_last

    if not isinstance(data, dict):
        return text, None, None, None

    session_id = data.get("session_id") or data.get("conversation_id")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
    if not usage and isinstance(data.get("stats"), dict):
        usage = data["stats"]

    if data.get("error"):
        err = data["error"]
        err_msg = err.get("message") if isinstance(err, dict) else str(err)
        return "", session_id, usage, str(err_msg or f"{provider_label} returned an error")

    for key in ("response", "result", "text", "content", "output", "message"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip(), session_id, usage, None

    return text, session_id, usage, None


async def _run_subprocess(
    cmd: List[str],
    *,
    stdin_text: Optional[str] = None,
    cwd: Optional[str] = None,
    timeout: float = 180.0,
) -> Tuple[int, str, str]:
    """Run a CLI subprocess safely with timeout and clean termination."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE if stdin_text is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd or None,
    )
    stdin_bytes = stdin_text.encode("utf-8") if stdin_text is not None else None
    try:
        stdout_b, stderr_b = await asyncio.wait_for(
            proc.communicate(input=stdin_bytes),
            timeout=timeout,
        )
    except (asyncio.TimeoutError, asyncio.CancelledError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        try:
            await proc.wait()
        except Exception:
            pass
        raise

    return (
        proc.returncode if proc.returncode is not None else 1,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


async def check_cli_health(provider_id: str) -> Dict[str, Any]:
    """Inspect whether a local CLI is installed and report version + config."""
    spec = LOCAL_CLI_SPECS[provider_id]
    cfg = _get_cli_config(provider_id)
    binary = resolve_cli_binary(provider_id)

    from ..settings import get_settings

    settings = get_settings()
    enabled = bool((settings.enabled_providers or {}).get(provider_id, False))

    version = None
    status = "not_installed"
    message = f"'{spec['default_binary']}' not found in PATH"

    if binary:
        try:
            rc, out, err = await _run_subprocess([binary, "--version"], timeout=5.0)
            raw_ver = (out or err or "").strip().splitlines()
            version = raw_ver[0][:120] if raw_ver else None
            if rc == 0:
                status = "ready"
                message = version or f"Found at {binary}"
            else:
                status = "error"
                message = (err or out or f"Exited with code {rc}").strip()[:200]
        except asyncio.TimeoutError:
            status = "error"
            message = f"Timed out checking '{binary} --version'"
        except Exception as exc:
            status = "error"
            message = str(exc)

    provider = LocalCliProvider(provider_id)
    models = await provider.get_models(include_even_if_missing=True)

    return {
        "id": provider_id,
        "label": spec["label"],
        "provider_name": spec["provider_name"],
        "default_binary": spec["default_binary"],
        "binary_path": binary,
        "configured_binary_path": cfg.get("binary_path") or "",
        "installed": bool(binary),
        "version": version,
        "status": status,
        "message": message,
        "auth_detected": _has_auth_hint(provider_id),
        "auth_hint": spec["auth_hint"],
        "install_hint": spec["install_hint"],
        "enabled": enabled,
        "read_only": bool(cfg.get("read_only", True)),
        "ephemeral_sessions": bool(cfg.get("ephemeral_sessions", False)),
        "custom_models": cfg.get("custom_models") or [],
        "model_count": len(models),
    }


async def get_all_local_cli_status() -> List[Dict[str, Any]]:
    return list(await asyncio.gather(*(check_cli_health(pid) for pid in LOCAL_CLI_PROVIDER_IDS)))


class LocalCliProvider(LLMProvider):
    """LLMProvider backed by a locally installed subscription CLI."""

    def __init__(self, provider_id: str):
        if provider_id not in LOCAL_CLI_SPECS:
            raise ValueError(f"Unsupported local CLI provider: {provider_id}")
        self.provider_id = provider_id
        self.spec = LOCAL_CLI_SPECS[provider_id]

    def _strip_prefix(self, model_id: str) -> str:
        prefix = f"{self.provider_id}:"
        return model_id[len(prefix):] if model_id.startswith(prefix) else model_id

    async def preflight_check(self) -> Optional[str]:
        """Fast local check (no extra LLM prompt burned) before starting a council run."""
        binary = resolve_cli_binary(self.provider_id)
        if not binary:
            return (
                f"{self.spec['label']} ('{self.spec['default_binary']}') is not installed "
                f"or not on PATH. Install it with: {self.spec['install_hint']}"
            )
        return None

    async def query(
        self,
        model_id: str,
        messages: List[Dict[str, str]],
        timeout: float = 180.0,
        temperature: float = 0.7,
        *,
        project_id: Optional[str] = None,
        cwd: Optional[str] = None,
        project_name: Optional[str] = None,
        project_instructions: str = "",
        read_only: Optional[bool] = None,
        ephemeral: Optional[bool] = None,
        deep_research: bool = False,
        allow_web_access: bool = False,
    ) -> Dict[str, Any]:
        del temperature  # Local subscription CLIs manage sampling internally

        binary = resolve_cli_binary(self.provider_id)
        if not binary:
            return {
                "error": True,
                "error_message": (
                    f"{self.spec['label']} binary ('{self.spec['default_binary']}') not found. "
                    f"Install it locally ({self.spec['install_hint']}) or configure its path in Settings."
                ),
            }

        cfg = _get_cli_config(self.provider_id)
        effective_read_only = bool(cfg.get("read_only", True)) if read_only is None else bool(read_only)
        effective_ephemeral = (
            bool(cfg.get("ephemeral_sessions", False)) if ephemeral is None else bool(ephemeral)
        )
        effective_web = bool(deep_research or allow_web_access)

        # Resolve project context if project_id was passed without an explicit cwd.
        # "__none__" explicitly isolates the run from any active workspace.
        if project_id and project_id != "__none__" and cwd is None:
            from ..projects import resolve_project_context

            ctx = resolve_project_context(project_id)
            cwd = ctx["cwd"]
            if ctx["project"]:
                project_name = project_name or ctx["project"]["name"]
                project_instructions = project_instructions or ctx["instructions"]
                if read_only is None:
                    effective_read_only = bool(ctx["read_only"])

        if cwd and not os.path.isdir(cwd):
            return {
                "error": True,
                "error_message": f"Project directory does not exist on this machine: {cwd}",
            }

        bare_model = self._strip_prefix(model_id).strip()
        use_explicit_model = bool(bare_model and bare_model.lower() != "default")

        prompt = format_messages_for_cli(
            messages,
            project_name=project_name,
            project_cwd=cwd,
            project_instructions=project_instructions,
            read_only=effective_read_only,
            deep_research=deep_research,
            allow_web_access=allow_web_access,
        )

        tmp_output_path: Optional[str] = None
        try:
            if self.provider_id == "cli-claude":
                cmd = [binary, "-p", "--output-format", "json"]
                if use_explicit_model:
                    cmd.extend(["--model", bare_model])
                if effective_read_only:
                    cmd.extend(["--permission-mode", "plan"])
                else:
                    cmd.extend(["--permission-mode", "dontAsk"])
                if effective_web:
                    cmd.extend(["--allowedTools", "WebSearch,WebFetch"])
                if effective_ephemeral:
                    cmd.append("--no-session-persistence")
                rc, stdout, stderr = await _run_subprocess(
                    cmd,
                    stdin_text=prompt,
                    cwd=cwd,
                    timeout=timeout,
                )
                content, session_id, usage, parse_err = _parse_claude_output(stdout)

            elif self.provider_id == "cli-codex":
                fd, tmp_output_path = tempfile.mkstemp(prefix="counsel_codex_", suffix=".txt")
                os.close(fd)
                cmd = [
                    binary,
                    "exec",
                    "--sandbox",
                    "read-only" if effective_read_only else "workspace-write",
                    "--skip-git-repo-check",
                    "--json",
                    "-o",
                    tmp_output_path,
                ]
                if effective_web:
                    cmd.extend(["-c", 'web_search="live"'])
                if use_explicit_model:
                    cmd.extend(["--model", bare_model])
                if cwd:
                    cmd.extend(["-C", cwd])
                if effective_ephemeral:
                    cmd.append("--ephemeral")
                cmd.append("-")
                rc, stdout, stderr = await _run_subprocess(
                    cmd,
                    stdin_text=prompt,
                    cwd=cwd,
                    timeout=timeout,
                )
                last_msg = ""
                try:
                    last_msg = Path(tmp_output_path).read_text(encoding="utf-8")
                except OSError:
                    pass
                content, session_id, usage, parse_err = _parse_codex_output(stdout, last_msg)

            elif self.provider_id == "cli-agy":
                # Antigravity CLI: headless `-p` soft-denies tools requiring approval
                # (including web fetch/search) under default request-review unless permitted.
                cmd = [binary, "-p", prompt, "--output-format", "json"]
                if effective_web:
                    cmd.append("--dangerously-skip-permissions")
                if use_explicit_model:
                    cmd.extend(["--model", bare_model])
                rc, stdout, stderr = await _run_subprocess(
                    cmd,
                    stdin_text=None,
                    cwd=cwd,
                    timeout=timeout,
                )
                content, session_id, usage, parse_err = _parse_generic_json_cli_output(
                    stdout, self.spec["label"]
                )

            else:
                # cli-gemini (Gemini CLI)
                cmd = [binary, "-p", prompt, "--output-format", "json"]
                if use_explicit_model:
                    cmd.extend(["--model", bare_model])
                rc, stdout, stderr = await _run_subprocess(
                    cmd,
                    stdin_text=None,
                    cwd=cwd,
                    timeout=timeout,
                )
                content, session_id, usage, parse_err = _parse_generic_json_cli_output(
                    stdout, self.spec["label"]
                )

            if rc != 0:
                detail = parse_err or (stderr or stdout or "").strip() or f"Exited with code {rc}"
                return {
                    "error": True,
                    "error_message": f"{self.spec['label']} error (exit {rc}): {detail[:800]}",
                }

            if parse_err:
                return {
                    "error": True,
                    "error_message": f"{self.spec['label']} error: {parse_err[:800]}",
                }

            result: Dict[str, Any] = {
                "content": content,
                "usage": usage,
                "error": False,
            }
            if session_id and not effective_ephemeral:
                result["cli_session_id"] = session_id
                resume_cmd = build_resume_command(self.provider_id, session_id, cwd=cwd)
                if resume_cmd:
                    result["cli_resume_command"] = resume_cmd
            if cwd:
                result["project_cwd"] = cwd
            return result

        except asyncio.TimeoutError:
            return {
                "error": True,
                "error_message": (
                    f"{self.spec['label']} timed out after {int(timeout)}s. "
                    "You can raise its timeout via environment variable or check if the CLI is waiting for sign-in."
                ),
            }
        except FileNotFoundError:
            return {
                "error": True,
                "error_message": f"{self.spec['label']} binary not found: {binary}",
            }
        except Exception as exc:
            return {
                "error": True,
                "error_message": f"{self.spec['label']} failed: {exc}",
            }
        finally:
            if tmp_output_path and os.path.exists(tmp_output_path):
                try:
                    os.unlink(tmp_output_path)
                except OSError:
                    pass

    async def get_models(self, *, include_even_if_missing: bool = False) -> List[Dict[str, Any]]:
        """Return models configured for this CLI when enabled or installed."""
        from ..settings import get_settings

        settings = get_settings()
        enabled = bool((settings.enabled_providers or {}).get(self.provider_id, False))
        binary = resolve_cli_binary(self.provider_id)

        if not include_even_if_missing and not enabled and not binary:
            return []

        cfg = _get_cli_config(self.provider_id)
        custom_models = cfg.get("custom_models") or []

        seen = set()
        models: List[Dict[str, Any]] = []

        def _append(mid: str, label: str) -> None:
            clean = str(mid or "").strip()
            if not clean or clean in seen:
                return
            seen.add(clean)
            models.append(
                {
                    "id": f"{self.provider_id}:{clean}",
                    "name": f"{label} [{self.spec['short_tag']}]",
                    "provider": self.spec["provider_name"],
                    "source": self.provider_id,
                    "is_free": True,
                    "is_local_cli": True,
                }
            )

        for entry in self.spec["default_models"]:
            _append(entry["id"], entry["name"])

        for raw in custom_models:
            if isinstance(raw, str) and raw.strip():
                _append(raw.strip(), raw.strip())
            elif isinstance(raw, dict) and raw.get("id"):
                _append(str(raw["id"]), str(raw.get("name") or raw["id"]))

        return models

    async def validate_key(self, api_key: str = "") -> Dict[str, Any]:
        del api_key
        health = await check_cli_health(self.provider_id)
        if health["status"] == "ready":
            return {"success": True, "message": f"{self.spec['label']} ready ({health['message']})"}
        return {"success": False, "message": health["message"]}

    async def live_test(
        self,
        *,
        model: str = "default",
        project_id: Optional[str] = None,
        timeout: float = 35.0,
    ) -> Dict[str, Any]:
        """Run a minimal live prompt through the CLI to confirm login & execution."""
        started = time.monotonic()
        res = await self.query(
            f"{self.provider_id}:{model or 'default'}",
            [{"role": "user", "content": "Reply with OK."}],
            timeout=timeout,
            project_id=project_id,
            read_only=True,
            ephemeral=True,
        )
        elapsed_ms = int((time.monotonic() - started) * 1000)
        if res.get("error"):
            return {
                "success": False,
                "message": res.get("error_message") or "Live CLI test failed",
                "latency_ms": elapsed_ms,
            }
        preview = (res.get("content") or "").strip()[:160]
        return {
            "success": True,
            "message": f"Connected! Response: {preview}",
            "response_preview": preview,
            "latency_ms": elapsed_ms,
        }
