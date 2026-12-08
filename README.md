&nbsp;
# Mini-Coding-Agent

This folder contains a small standalone coding agent:

- code: `mini_coding_agent.py`
- CLI: `mini-coding-agent`

It is a minimal local agent loop with:

- workspace snapshot collection
- stable prompt plus turn state
- structured tools
- approval handling for risky tools
- transcript and memory persistence
- bounded delegation

The model backend defaults to a local Ollama model, and can also talk to any
OpenAI-compatible provider with your own API key (see **Model Providers**).

&nbsp;
## Voice coding assistant

The original goal of this project is a **voice conversation coding agent** — a
pair-programming partner a developer talks to out loud. That front-end lives in
`voice_agent.py` and `voice_io.py` on top of the same agent core:

```bash
python voice_agent.py                 # press Enter, speak a request (Korean by default)
python voice_agent.py --hands-free    # always listening, no keyboard
python voice_agent.py --input text    # type requests, hear the answers
python voice_agent.py --lang en       # English conversation
python voice_agent.py --tts none      # no spoken output
python voice_agent.py --mic-device 2  # pick an input device (list: python -m sounddevice)
./run_qwen4.sh voice                  # voice mode on local Qwen4-35B-A3B
```

- **Speech in** — the microphone is recorded with simple loudness-based
  start/stop detection and transcribed locally with
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Workspace file
  names are fed to the recognizer as hints so `"리드미"` resolves to `README`.
- **Speech out** — answers are split into a short spoken summary (`<say>...`)
  and on-screen details (code, paths, diffs), spoken with the operating
  system's own voices (Windows SAPI / macOS `say` / `espeak`). No cloud TTS.
- **Safe by voice** — risky tools (file writes, shell commands) are read out and
  confirmed by voice before they run.
- **Mic timeout** — if the microphone does not open within 10 s (no permission,
  or an unresponsive virtual/remote-desktop device), the agent falls back to
  typed input instead of hanging.
- **Voice commands** — say *stop, repeat, details, status, reset, help, exit*
  (both Korean and English), or type the `/`-prefixed form.

Voice input needs three extra packages; without them the agent falls back to
typed input automatically:

```bash
pip install sounddevice numpy faster-whisper
```

&nbsp;
## WEBIG.AI (WeAid) integration

WEBIG.AI is a full desktop voice assistant named **WeAid** (weather, web search,
apps, windows, HUD). The integration runs it fully local on the same
Qwen4-35B-A3B and hands coding requests about your workspace to
mini-coding-agent through a WeAid plugin.

```bash
integrations/weaid/setup_weaid.sh   # clone to ~/Desktop/WEBIG.AI, rename, venv, plugin link, local settings
integrations/weaid/run_weaid.sh     # start WeAid
```

- **Attribution and license.** WEBIG.AI is a modified version of
  [Mark-LVIII](https://github.com/FatihMakes/Mark-LVIII) by FatihMakes, licensed
  CC BY-NC 4.0 (non-commercial only). `rebrand.py` renames it
  (Mark-LVIII → WEBIG.AI, JARVIS → WeAid, J.A.R.V.I.S → W.E.A.I.D), keeps the
  original `LICENSE`, and writes `NOTICE-WEBIG.AI.md` noting the changes. It lives
  in its own folder and is not part of this repository. Only the files in
  `integrations/weaid/` live here, under this repo's license.
- **Local pipeline:** Whisper (speech in) → `qwen4:35b-a3b` via Ollama → macOS
  voice (speech out). No Gemini key is needed.
- **Plugin `mini_coding_agent`:** "explain / find / fix / test ... in our project"
  goes to mini-coding-agent. Read-only by default. If a request needs files written
  or commands run, WeAid shows its on-screen confirmation before anything happens.
- **Constitution:** both assistants follow the five articles in
  [constitution.py](constitution.py). It is in their prompts, and Article 1 is
  also enforced in code. An utterance that is only "멈춰", "스탑" or "stop"
  (typed or spoken) interrupts at once and never reaches the model; the
  assistant then waits for the next instruction.
  `apply_constitution.py` applies this to WEBIG.AI.
- **Microphone guard:** `apply_mic_guard.py` makes WeAid open the microphone with
  a 10 s deadline instead of freezing at startup, and tells the user when the
  microphone delivers no signal at all (for example a Mac mini with only a
  remote-desktop virtual device), pointing to the phone microphone in the
  Remote Control dashboard, which is served over HTTPS so browsers allow it.
- **Mac app:** `integrations/weaid/macos/build_macos.sh` builds a self-contained
  `WeAid.app` and `dist/WeAid-<version>-arm64.dmg` (Apple Silicon; Python and all
  libraries inside, about 480 MB). The Qwen4 model is not included: the app asks
  Ollama for it on first run. The build is ad-hoc signed only, so recipients must
  right-click → Open the first time. Settings live in
  `~/Library/Application Support/WeAid`, the log in `~/Library/Logs/WeAid.log`.
  The DMG is CC BY-NC 4.0 material: non-commercial distribution only.
- **Wake word:** still uses openWakeWord's `hey_jarvis` model, because no "WeAid"
  model exists yet. Training a custom one is a separate step.
- Settings (env vars): `MINI_CODING_AGENT_WORKSPACE` (default: this repo),
  `MINI_CODING_AGENT_MODEL`, `MINI_CODING_AGENT_HOST`, `MINI_CODING_AGENT_LANG`.
  Setup options: `WEAID_DIR`, `WEAID_VOICE` (default `Yuna`), `WEAID_STT_MODEL`.

&nbsp;
## Model Providers

Pick a backend with `--provider`. `ollama` runs fully local; every other
provider is an official OpenAI-compatible endpoint you reach with **your own**
API key (from its environment variable or `--api-key`):

| Provider | Env var | Example default model |
|---|---|---|
| `ollama` (default) | — | `qwen4:35b-a3b` (local) |
| `openrouter` | `OPENROUTER_API_KEY` | `deepseek/deepseek-chat` |
| `deepseek` | `DEEPSEEK_API_KEY` | `deepseek-chat` |
| `openai` | `OPENAI_API_KEY` | `gpt-4o-mini` |
| `groq` | `GROQ_API_KEY` | `llama-3.3-70b-versatile` |
| `together` | `TOGETHER_API_KEY` | `deepseek-ai/DeepSeek-V3` |
| `mistral` | `MISTRAL_API_KEY` | `mistral-small-latest` |
| `custom` | `MINI_AGENT_API_KEY` | `--base-url` to any local/remote server |

```bash
# A frontier cloud model for the hard turns, with local Ollama as a safety net:
python voice_agent.py --provider openrouter --model deepseek/deepseek-chat --fallback ollama

# A local OpenAI-compatible server (vLLM, LM Studio, llama.cpp, ...):
python mini_coding_agent.py --provider custom --base-url http://127.0.0.1:8000/v1 --model my-model
```

`--fallback` takes a comma-separated list of providers to try, in order, when
the primary one fails (missing key, network down, rate limit). In voice mode the
agent says it is switching to the backup before it does.

<a href="https://magazine.sebastianraschka.com/p/components-of-a-coding-agent">
  <img src="https://substack-post-media.s3.amazonaws.com/public/images/49b97718-57f4-4977-99c8-8ad5c4d32af3_1548x862.png" width="500px">
</a>

<br>

**[The detailed tutorial: Components of a Coding Agent](https://magazine.sebastianraschka.com/p/components-of-a-coding-agent)**


&nbsp;
## Six Core Components

<a href="https://magazine.sebastianraschka.com/p/components-of-a-coding-agent">
  <img alt="Six core components of a coding agent" src="https://sebastianraschka.com/images/github/mini-coding-agent/six-components.webp" width="500px">
</a>

This coding harness is organized around six practical building blocks:

1. **Live repo context**  
   The agent collects stable workspace facts upfront, such as repo layout, instructions, and git state.
2. **Prompt shape and cache reuse**  
   A stable prompt prefix, which is separate from the changing request, transcript, and memory so repeated model calls can reuse the static parts efficiently.
3. **Structured tools, validation, and permissions**  
   The model works through named tools with checked inputs, workspace path validation, and approval gates instead of free-form arbitrary actions.
4. **Context reduction and output management**  
   Long outputs are clipped, repeated reads are deduplicated, and older transcript entries are compressed to keep prompt size under control.
5. **Transcripts, memory, and resumption**  
   The runtime keeps both a full durable transcript and a smaller working memory so sessions can be resumed while preserving important state via working memory.
6. **Delegation and bounded subagents**  
   Scoped subtasks can be delegated to helper agents that inherit enough context to help (but operate within limits).

&nbsp;
## Quick start: local Qwen4-35B-A3B

The default local model is **Qwen4-35B-A3B** (`qwen4:35b-a3b`, ~37 GB MoE with
~3B active parameters per token). On macOS:

```bash
brew install ollama && brew services start ollama
ollama pull qwen4:35b-a3b
./run_qwen4.sh                      # interactive
./run_qwen4.sh "README를 요약해줘"   # one-shot
```

`run_qwen4.sh` starts Ollama and pulls the model if needed, then forwards any
other flag to `mini_coding_agent.py`. Defaults tuned for this model:
`--num-ctx 16384`, `--keep-alive 30m`, `--max-new-tokens 2048`, and thinking
disabled (`think: false`) so the agent receives `<tool>`/`<final>` directly.
About 48 GB of unified memory is recommended. With less, Ollama splits the
model between GPU and CPU, which still works but runs slower.

&nbsp;
## Requirements

You need:

- Python 3.10+
- Ollama installed
- an Ollama model pulled locally

Optional:

- `uv` for environment management and the `mini-coding-agent` CLI entry point

This project has no Python runtime dependency beyond the standard library, so you can run it directly with `python mini_coding_agent.py` if you do not want to use `uv`.

&nbsp;
## Install Ollama

Install Ollama on your machine so the `ollama` command is available in your shell.

Official installation link: [ollama.com/download](https://ollama.com/download)

Then verify:

```bash
ollama --help
```

Start the server:

```bash
ollama serve
```

In another terminal, pull a model. Example:

```bash
ollama pull qwen3.5:4b
```

Qwen 3.5 model library:

- [ollama.com/library/qwen3.5](https://ollama.com/library/qwen3.5)

The default in this project is `qwen4:35b-a3b`. On smaller machines, pass a lighter model with `--model`, for example `--model qwen3.5:4b`. The agent just sends prompts to Ollama's `/api/generate` endpoint.

&nbsp;
## Project Setup

Clone the repo or your fork and change into it:

```bash
git clone https://github.com/rasbt/mini-coding-agent.git
cd mini-coding-agent
```

If you forked it first, use your fork URL instead:

```bash
git clone https://github.com/<your-github-user>/mini-coding-agent.git
cd mini-coding-agent
```



&nbsp;
## Basic Usage

Start the agent:

```bash
cd mini-coding-agent
uv run mini-coding-agent
```

Without `uv`, run the script directly:

```bash
cd mini-coding-agent
python mini_coding_agent.py
```

By default it uses:

- model: `qwen4:35b-a3b`
- approval: `ask`

For a concrete usage example, see [EXAMPLE.md](EXAMPLE.md).

&nbsp;
## Approval Modes

Risky tools such as shell commands and file writes are gated by approval.

- `--approval ask`
  prompts before risky actions (default and recommended)
- `--approval auto`
  allows risky actions automatically, including arbitrary command execution and file writes by the model; use only with trusted prompts and trusted repositories
- `--approval never`
  denies risky actions

Example:

```bash
uv run mini-coding-agent --approval auto
```



&nbsp;
## Resume Sessions

The agent saves sessions under the target workspace root in:

```text
.mini-coding-agent/sessions/
```

Resume the latest session:

```bash
uv run mini-coding-agent --resume latest
```


Resume a specific session:

```bash
uv run mini-coding-agent --resume 20260401-144025-2dd0aa
```


&nbsp;
## Interactive Commands

Inside the REPL, slash commands are handled directly by the agent instead of
being sent to the model as a normal task.

- `/help`
  shows the list of available interactive commands
- `/memory`
  prints the distilled session memory, including the current task, tracked files, and notes
- `/session`
  prints the path to the current saved session JSON file
- `/reset`
  clears the current session history and distilled memory but keeps you in the REPL
- `/exit`
  exits the interactive session
- `/quit`
  exits the interactive session; alias for `/exit`

&nbsp;
## Main CLI Flags

```bash
uv run mini-coding-agent --help
```

Without `uv`:

```bash
python mini_coding_agent.py --help
```

CLI flags are passed before the agent starts. Use them to choose the workspace,
model connection, resume behavior, approval mode, and generation limits.

Important flags:

- `--cwd`
  sets the workspace directory the agent should inspect and modify; default: `.`
- `--provider`
  model backend: `ollama` (local, default) or a cloud provider — see **Model Providers**
- `--model`
  model id for the chosen provider; default: that provider's own default model
- `--api-key` / `--base-url`
  API key for a cloud provider (else its env var), and an override for the provider URL
- `--fallback`
  comma-separated providers to try when the primary fails, e.g. `--fallback ollama`
- `--host`
  points the agent at the Ollama server URL (usually not needed); default: `http://127.0.0.1:11434`
- `--ollama-timeout`
  how long the client waits for any provider's response; default: `300` seconds
- `--resume`
  resumes a saved session by id or uses `latest`; default: start a new session
- `--approval`
  controls how risky tools are handled: `ask`, `auto`, or `never`; default: `ask`
- `--max-steps`
  limits how many model and tool turns are allowed for one user request; default: `6`
- `--max-new-tokens`
  caps the model output length for each step; default: `2048`
- `--num-ctx`
  Ollama context window in tokens; default: `16384`
- `--keep-alive`
  how long Ollama keeps the model loaded between requests; default: `30m`
- `--temperature`
  controls sampling randomness; default: `0.2`
- `--top-p`
  controls nucleus sampling for generation; default: `0.9`

&nbsp;
## Example

See [EXAMPLE.md](EXAMPLE.md)

&nbsp;
## Notes & Tips

- The agent expects the model to emit either `<tool>...</tool>` or `<final>...</final>`.
- Different Ollama models will follow those instructions with different reliability.
- If the model does not follow the format well, use a stronger instruction-following model.
- The agent is intentionally small and optimized for readability, not robustness.
