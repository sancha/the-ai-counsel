# Local Subscription CLIs & Project Switcher

Run **The AI Counsel** with your existing **Claude**, **OpenAI (ChatGPT)**, and **Google (Gemini)** subscriptions — **with zero API keys** — and switch seamlessly between local project repositories.

---

## 1. Install & Sign In to Your Local CLIs (Personal Machine)

Install only the CLIs you plan to use, then launch each one once interactively to sign in with your subscription:

| Provider | CLI | Install | Sign-in |
| :--- | :--- | :--- | :--- |
| **Anthropic (Claude Pro / Max)** | `claude` | `npm install -g @anthropic-ai/claude-code` | Run `claude` once and follow the browser login prompt |
| **OpenAI (ChatGPT Plus / Pro)** | `codex` | `npm install -g @openai/codex` | Run `codex` once and sign in with ChatGPT *(alternatively, use built-in ChatGPT OAuth under Settings → LLM API Keys & CLIs → Subscription Logins)* |
| **Google (Free / Google AI Pro / Ultra)** | `agy` | `curl -fsSL https://antigravity.google/cli/install.sh \| bash` *(macOS/Linux)* or `irm https://antigravity.google/cli/install.ps1 \| iex` *(Windows PowerShell)* | Run `agy` once and sign in with your Google account |
| **Google (Enterprise Code Assist / API)** | `gemini` *(optional)* | `npm install -g @google/gemini-cli` | Run `gemini` once (note: individual accounts moved to `agy` on June 18, 2026) |

---

## 2. Start The AI Counsel Locally

```bash
uv sync
npm install --prefix frontend
./start.sh
```

Open **http://localhost:5173** (or **http://localhost:8001** if serving the built frontend).

---

## 3. Enable Local CLIs in Settings (No API Keys)

1. Open **Settings → LLM API Keys & CLIs**.
2. Under **Local Subscription CLIs (No API Keys)**, verify the green **Installed** badge for each CLI.
3. Toggle each CLI **ON** and click **Live Test** to confirm your local login works.
4. Click **Options** on any CLI if you want to:
   - Keep **Read-only safety mode** enabled *(default: ON — CLIs can inspect files in your project without editing disk)*,
   - Toggle **Ephemeral CLI sessions** *(default: OFF — captures resumable session IDs so Stage 1 cards show a one-click **Resume in CLI** button)*,
   - Set a custom binary path or add custom model IDs (e.g. `opus`, `gpt-5.4`, `gemini-3.1-pro-high`).
5. Pick your Council members & Chairman (e.g. `Claude (CLI Default)`, `Codex (CLI Default)`, `Antigravity (CLI Default)`) under **Council Setup** or **Settings → Council Config**.

> **Tip:** Choosing the **`default`** model for a CLI omits `--model` so the CLI automatically uses your subscription's latest default model.

---

## 4. Register & Switch Between Projects

1. Click **+ Projects** in the left sidebar (or open **Settings → Projects & Workspaces**).
2. Add your local repository folders (you can paste a path or click **Browse…** on localhost).
   - Git repos and context files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) are detected automatically.
   - Optionally add **Per-Project Council Instructions** and keep **Read-only deliberation** checked.
3. Switch projects anytime from the **Active Project** dropdown in the sidebar or the project bar at the top of any chat:
   - Every local CLI (`claude`, `codex`, `agy`) runs with `cwd` set to the selected project folder.
   - Toggle **Filter history** in the sidebar to view only conversations belonging to the active project.
   - Removing a project from the list never modifies or deletes files on disk.

---

## 5. Handoff & Continuing Sessions

Local CLI runs stay on your machine and do **not** clutter `claude.ai`, `chatgpt.com`, or `gemini.google.com`. When you want to continue a session elsewhere:

- **Resume in CLI (Stage 1 cards):** Click **Resume in CLI** to copy the exact `cd "<project>" && claude --resume <id>` (or `codex resume <id>`) command.
- **Copy Handoff (Stage 3 verdict):** Click **Copy Handoff** to copy a clean Markdown summary of your question, project name, and the Chairman's verdict ready to paste into any web app or terminal.

---

## 6. Access From Anywhere on Cloudflare Free Plan ($0)

Because the CLIs and your project folders live on your personal machine, the cleanest way to access the web UI from your phone or another laptop on the **Cloudflare Free plan** is a **named Cloudflare Tunnel + Cloudflare Zero Trust Access**:

1. Start the app in single-port mode (`127.0.0.1:8001`, serving both the built UI and `/api/*` on the same origin):
   ```bash
   ./scripts/start-tunnel-host.sh
   ```
   *(This builds `frontend/dist` automatically on first run and writes `frontend/dist/config.js` so HTTPS tunnel requests use same-origin API URLs.)*
2. Install `cloudflared` on your personal machine (`brew install cloudflared` on macOS, `winget install Cloudflare.cloudflared` on Windows, or official Linux package).
3. Copy your tunnel's connector token from **Cloudflare Zero Trust → Networks → Tunnels → `the-ai-counsel` → Configure**, then either:
   - Install it once as a background service (`sudo cloudflared service install <TOKEN>`), **or**
   - Put `CLOUDFLARE_TUNNEL_TOKEN=<TOKEN>` in your local `.env` (gitignored) and `./scripts/start-tunnel-host.sh` will start both the app and `cloudflared` together.
4. Protect the hostname with **Cloudflare Zero Trust → Access → Applications** (free up to 50 users) so only your own email can reach it.

---

## 7. Headless Deep Research via `/api/ask` (e.g., `podcast-feed`)

External automation running on the same machine (such as `podcast-feed --counsel`) can call `POST http://127.0.0.1:8001/api/ask` with:

```json
{
  "content": "Compare sub-4-bit KV cache quantization schemes for long-context decoding",
  "execution_mode": "full",
  "web_search": true,
  "deep_research": true,
  "project_id": "__none__",
  "timeout": 600
}
```

- `deep_research: true` enables native per-CLI web research in Stage 1 (`--allowedTools WebSearch,WebFetch` on Claude CLI while staying in read-only `plan` mode, `-c web_search="live"` on Codex CLI in `read-only` sandbox, and deep-research search instructions for Antigravity/Gemini CLI) with an extended minimum timeout (`600s`, configurable via `LLM_COUNCIL_DEEP_RESEARCH_TIMEOUT`).
- `project_id: "__none__"` isolates the call from whatever repository is currently selected as the active project in the web UI.

