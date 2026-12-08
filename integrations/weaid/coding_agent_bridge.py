"""WeAid (WEBIG.AI) plugin: hand coding requests to mini-coding-agent.

Install with `integrations/weaid/setup_weaid.sh`, which symlinks this file
into WEBIG.AI's `plugins/` folder. Because it is a symlink, the repo root is
found from this file's real location, and edits here take effect on the next
WeAid start without reinstalling.

This file is part of mini-coding-agent (Apache-2.0). It only talks to WeAid
through its documented plugin interface (PLUGIN / run) and its confirmation
gate; no WEBIG.AI code is copied here.

Settings (environment variables, all optional):
    MINI_CODING_AGENT_HOME       mini-coding-agent folder (default: found from this file)
    MINI_CODING_AGENT_WORKSPACE  folder the agent works in (default: this repo)
    MINI_CODING_AGENT_MODEL      Ollama model (default: qwen4:35b-a3b)
    MINI_CODING_AGENT_HOST       Ollama URL (default: http://127.0.0.1:11434)
    MINI_CODING_AGENT_LANG       answer language (default: ko)
"""

import os
import sys
import threading
from pathlib import Path

# Where mini-coding-agent lives: MINI_CODING_AGENT_HOME (set by the Mac app,
# which ships real copies, not symlinks), else this file's real location.
REPO_ROOT = Path(os.environ.get("MINI_CODING_AGENT_HOME") or Path(__file__).resolve().parents[2])

PLUGIN = {
    "name": "mini_coding_agent",
    "tier": "core",  # keep it when a local model's tool budget is tight
    "description": (
        "Local coding agent for the user's registered workspace folder "
        "(the mini-coding-agent project unless configured otherwise). Use it for "
        "any request about that workspace's code: explain or summarise files, "
        "find where something is, fix bugs, add or change code, write tests, run "
        "tests or shell commands, check git status. Pass the user's request as "
        "`task`, in their words. Set allow_changes=true only when the request "
        "needs files written or commands run; the user confirms on screen first. "
        "For a brand-new standalone project use dev_agent instead; for a quick "
        "snippet not tied to the workspace use code_helper."
    ),
    "brief": (
        "Coding agent for the user's workspace: explain, edit, test code. "
        "task=request; allow_changes=true to write files or run commands."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "task": {
                "type": "STRING",
                "description": "The coding request, in the user's own words.",
            },
            "allow_changes": {
                "type": "BOOLEAN",
                "description": "true if files must be written or commands run (asks the user first).",
            },
            "workspace": {
                "type": "STRING",
                "description": "Optional folder path; omit to use the configured workspace.",
            },
        },
        "required": ["task"],
    },
}

# One agent run at a time: two concurrent runs would fight over the same
# workspace files and the same local model.
_RUN_LOCK = threading.Lock()


def _settings():
    return {
        "workspace": os.environ.get("MINI_CODING_AGENT_WORKSPACE") or str(REPO_ROOT),
        "model": os.environ.get("MINI_CODING_AGENT_MODEL") or "qwen4:35b-a3b",
        "host": os.environ.get("MINI_CODING_AGENT_HOST") or "http://127.0.0.1:11434",
        "language": os.environ.get("MINI_CODING_AGENT_LANG") or "ko",
    }


def _import_agent():
    """Import mini-coding-agent from the repo (stdlib only, no install needed)."""
    root = str(REPO_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import mini_coding_agent  # noqa: E402
    import voice_io  # noqa: E402

    return mini_coding_agent, voice_io


def run_agent(task, workspace, allow_changes, settings=None):
    """Run one request through mini-coding-agent. Returns (spoken, details)."""
    settings = settings or _settings()
    mca, vio = _import_agent()
    argv = [
        "--cwd", workspace,
        "--provider", "ollama",
        "--model", settings["model"],
        "--host", settings["host"],
        # The WeAid confirmation gate already asked before an allow_changes
        # run, so tools run without a second prompt; otherwise risky tools
        # are refused outright (read-only).
        "--approval", "auto" if allow_changes else "never",
        "--max-steps", "10",
    ]
    args = mca.build_arg_parser().parse_args(argv)
    with _RUN_LOCK:
        agent = mca.build_agent(args, voice_mode=True, language=settings["language"])
        answer = agent.ask(task)
    spoken, details = vio.split_answer(answer)
    if not spoken:
        spoken = vio.spoken_reply(answer, language=settings["language"])
    return spoken, details


def _log(player, text):
    if player is None:
        return
    try:
        player.write_log(text)
    except Exception:
        pass


def _show(player, details):
    if player is None or not details:
        return
    try:
        player.show_content("CODING AGENT", details)
    except Exception:
        pass


def _execute(task, workspace, allow_changes, player):
    try:
        spoken, details = run_agent(task, workspace, allow_changes)
    except Exception as exc:  # never raise into WeAid
        _log(player, f"SYS: mini-coding-agent failed: {exc}")
        return f"The coding agent failed: {exc}"
    _show(player, details)
    _log(player, f"WeAid: {spoken}")
    return spoken


def run(parameters: dict, player=None, session_memory=None) -> str:
    parameters = parameters or {}
    task = str(parameters.get("task") or "").strip()
    if not task:
        return "Tell me what the coding agent should do."
    workspace = str(parameters.get("workspace") or "").strip() or _settings()["workspace"]
    workspace = os.path.expanduser(workspace)
    if not os.path.isdir(workspace):
        return f"The workspace folder {workspace} does not exist."
    allow_changes = parameters.get("allow_changes") in (True, "true", "True", 1, "1")

    _log(player, f"SYS: mini-coding-agent ({'changes allowed' if allow_changes else 'read-only'}) — {task}")
    if not allow_changes:
        return _execute(task, workspace, False, player)

    # Writing files or running commands: park it behind WeAid's on-screen
    # confirmation, the same gate its own irreversible actions use.
    try:
        from core import confirm
    except Exception:
        return ("I cannot ask for confirmation here, so I will not let the coding "
                "agent change files. Ask again without changes, or run it directly.")

    # After CONFIRM, WeAid runs this on a worker thread and logs the result;
    # _execute also puts the agent's details in the HUD content panel.
    return confirm.request(
        key="mini_coding_agent",
        title="Coding agent: change files / run commands",
        detail=f"Workspace: {workspace}\nTask: {task}",
        run=lambda: _execute(task, workspace, True, player),
    )
