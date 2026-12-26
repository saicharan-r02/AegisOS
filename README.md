<div align="center">

# 🛡️ AegisOS — PR Pilot & Autonomous Engineering Runtime
### From GitHub issue to merged-ready PR, backed by a guarded multi-agent runtime

[![Live Demo](https://img.shields.io/badge/Live_Demo-PR_Pilot-46e3b7?style=for-the-badge&logo=render&logoColor=white)](https://aegisos-voyv.onrender.com/pr-pilot)
[![CI](https://github.com/saicharan-r02/AegisOS/actions/workflows/ci.yml/badge.svg)](https://github.com/saicharan-r02/AegisOS/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/Version-2.1.1-00d2ff?style=for-the-badge)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-4a7fdb?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![Security Policy](https://img.shields.io/badge/Security-In--Code_Sandboxed-d942ff?style=for-the-badge&logo=shield)](SECURITY.md)
[![License](https://img.shields.io/badge/License-MIT-f5b731?style=for-the-badge)](LICENSE)

<p align="center">
  <strong>AegisOS</strong> pairs the interactive <strong>PR Pilot</strong> web interface with a guarded engineering runtime that analyzes GitHub issues, drafts patches and PR guides, and executes branch creation, patching, local verification, commits, and pull requests.
</p>

<p align="center">
  <a href="https://aegisos-voyv.onrender.com/pr-pilot">
    <img src="docs/images/pr-pilot-01-home.png" alt="PR Pilot front page: torn code with a needle to stitch it, and a field for a GitHub issue link" width="900">
  </a>
</p>

[🌐 Live Demo](#-live-demo) ·
[Quickstart](#-quickstart-in-60-seconds) ·
[How PR Pilot Works](#-how-pr-pilot-works) ·
[Architecture & Security](#-architecture--security) ·
[Deploy](#-deploy) ·
[CLI Reference](#-cli-command-reference) ·
[Documentation](#-documentation-index)

</div>

---

## 🌐 Live Demo

**Try PR Pilot in your browser: [https://aegisos-voyv.onrender.com/pr-pilot](https://aegisos-voyv.onrender.com/pr-pilot)**

**Demo video:** [Watch the PR Pilot walkthrough](docs/videos/pr-pilot-demo.mp4) (MP4).

1. Open the link and paste any public GitHub issue URL (for example `https://github.com/intelowlproject/IntelOwl/issues/4202`).
2. Optionally add your GitHub username so every command in the PR guide is filled in for you.
3. Click **Analyze & solve issue** and wait for the four result tabs.

> **Heads-up:** the demo runs on a Render free instance, which goes to sleep when idle. The first request after a quiet period can take around a minute while it wakes up. Please don't paste secrets or private code into the hosted demo.

---

## 🛫 How PR Pilot Works

Launch the server (`aegis server --port 8000`) and open `http://127.0.0.1:8000/pr-pilot`, or use the [live demo](https://aegisos-voyv.onrender.com/pr-pilot). The front page shows a sample bug you can sew up by dragging the needle.

| Sample bug, stitched | While it works |
| --- | --- |
| ![The sample code after stitching](docs/images/pr-pilot-02-stitched.png) | ![Analysis in progress](docs/images/pr-pilot-03-analyzing.png) |

### 1. Paste a GitHub issue

Paste an issue link, and optionally your GitHub username and any extra code or logs, then analyze (`POST /api/pr-pilot/analyze`). The server reads the issue from GitHub and asks the model, through NVIDIA NIM, for a cause and a patch. It also reads up to three source files that the issue or the model names, and builds the patch from the model's edits to those files, so that it applies with `git apply`. Pasted text is used as it is, without reading the repository.

### 2. Read the result

One page, five parts: analysis, patch, tests, git checklist and pull request text. Everything in the pull request text can be edited.

| Analysis | Patch |
| --- | --- |
| ![Analysis](docs/images/pr-pilot-04-analysis.png) | ![Patch](docs/images/pr-pilot-05-patch.png) |

The screenshots use a built-in example issue with stand-in replies, not a real repository.

### 3. Run the fix

**Run the fix** (`POST /api/pr-pilot/execute`) shallow-clones the repository into `workspaces/`, creates the fix branch, applies the patch (`git apply`; if that fails, one model edit pass over the affected files), checks that changed Python files parse, commits, and opens a pull request when `GITHUB_TOKEN` and your fork are available. It does **not** run the project's tests.

Because it acts with the server's GitHub token, the web page offers it only when opened on the machine running the server. A deployed site shows the analysis, patch, tests, checklist and pull request text, without **Run the fix**. API clients elsewhere need `AEGIS_PR_PILOT_TOKEN` in the `X-Aegis-Token` header.

Every execute run ends in one of three statuses:

| Status | Meaning |
| :--- | :--- |
| `PR_OPENED` | The branch was pushed to your fork and a pull request was opened. Requires `GITHUB_TOKEN` **and** your GitHub username (with a fork of the repo). The PR targets the repository's default branch. |
| `COMMITTED_LOCAL` | The patch was applied and committed on a local branch, but no PR was opened (for example, no username or token was provided). |
| `NO_CHANGES` | The patch could not be applied automatically, so nothing was committed; the workspace is kept for manual review. |

The result panel shows `Workspace: (removed after the run)` once the clone has been pruned (see [run history & workspaces](#5-save-pr-pilot-runs-in-a-database-optional-recommended-when-deployed)).

You can also call the API directly:

```bash
curl -X POST http://127.0.0.1:8000/api/pr-pilot/analyze \
  -H "Content-Type: application/json" \
  -d '{"issue_url": "https://github.com/OWASP/OpenCRE/issues/1215", "github_username": "saicharan-r02"}'
```

> **Note on API Authentication**: `AEGIS_API_TOKEN` is optional; when set in `.env`, `/api/*` requires the `X-Aegis-Token` header; the `/api/events` WebSocket, `/docs`, and static pages are exempt.

---

## 🚀 Quickstart in 60 Seconds

### 1. Installation & Environment
```powershell
git clone https://github.com/saicharan-r02/AegisOS.git
cd AegisOS

python -m venv .venv
.\.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate

python -m pip install -r requirements.txt
python -m pip install -e .

cp .env.example .env
# Edit .env and set NVIDIA_API_KEY (and GITHUB_TOKEN for automatic PR creation)
```

### 2. Build the sandbox image (once)
```powershell
docker build -f Dockerfile.sandbox-python -t aegis-sandbox-python:latest .
```
Without Docker, you can use `aegis run ... --unsafe-local` (in-code command policy still applies).

### 3. Build the PR Pilot UI (once)
The web UI is a Vite + React + TypeScript app in `web/`. Node.js 20.19+ or 22.12+ is required (CI and the Docker image use Node 22). The build writes to `aegis_os/static/`, which is generated and git-ignored.
```powershell
cd web
npm install
npm run build
cd ..
```

### 4. Launch PR Pilot
```powershell
aegis doctor
aegis server --port 8000
```

Open `http://127.0.0.1:8000` in your browser. If the UI has not been built, `/pr-pilot` answers with `503` and the build command above.

**UI development:** run `aegis server --port 8000` in one terminal and `npm run dev` inside `web/` in another. Vite serves the app on `http://localhost:5173` with hot reload and proxies `/api` to the API server. `npm run lint`, `npm test` and `npm run build` lint, test and type-check the UI; the Docker image and CI run the same build.

### 5. Save PR Pilot runs in a database (optional, recommended when deployed)
Every analyze and execute run is saved as one row in the `pr_pilot_runs` table. With no setup a local SQLite file (`.aegis/pr_pilot.db`) is used. On a host whose disk is wiped on restart (Render free), use PostgreSQL. [Neon](https://neon.com) has a free plan with no expiry.

1. Create a Neon project, click **Connect**, and copy the connection string. Use the **pooled** one (its host contains `-pooler`); it suits a server that opens a short connection per save.
2. Put it in `.env` locally, or in the Render environment variables (never commit it):

```
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

3. Run `pip install -r requirements.txt` once (adds the `psycopg` driver), then start the server. The banner shows `Run history   : PostgreSQL <host>/<db>` and the table is created automatically.
4. Look at the saved runs from any shell with `psql` (or Neon's **SQL Editor**):

```powershell
psql $env:DATABASE_URL -c "SELECT created_at, kind, status, owner, repo, issue_number, pr_url FROM pr_pilot_runs ORDER BY created_at DESC LIMIT 10;"
```

Cloned repositories are not stored in the database: they are temporary working copies in `workspaces/`. PR Pilot keeps the newest 5 and deletes older ones after each run (`AEGIS_PR_PILOT_KEEP_WORKSPACES`; `0` deletes each clone right after its run). If the database is unreachable, PR Pilot keeps working and that run is simply not saved.

Speed: a run is saved after its response has been sent, on two dedicated background threads that no other request uses, with at most 25 saves waiting. A slow or unreachable database therefore cannot slow PR Pilot or any other page; at worst the newest runs are not saved and a warning is logged.

---

## 🚢 Deploy

### Render (what the [live demo](https://aegisos-voyv.onrender.com/pr-pilot) uses)
The repo ships a [`render.yaml`](render.yaml) Blueprint: it builds the multi-stage [`Dockerfile`](Dockerfile) (React UI first, then the Python API), runs on the free plan, and health-checks `/healthz`.

1. In Render, choose **New → Blueprint** and connect this repository.
2. When prompted, set `NVIDIA_API_KEY` and `GITHUB_TOKEN` (both are declared with `sync: false`, so they are never stored in the repo).
3. Add `DATABASE_URL` (see [step 5](#5-save-pr-pilot-runs-in-a-database-optional-recommended-when-deployed)) so run history survives restarts; a free instance's disk is wiped on restart.

### Docker Compose (local)
```bash
docker compose up --build
```
This serves PR Pilot on `http://localhost:8000`, reachable from this machine only, and persists state under `.aegis/`. The project folder is mounted into the container, so run it only on a machine you trust (see [SECURITY.md](SECURITY.md)).

---

## 🧠 Architecture & Security

- **Execution Safety**: Hardened Docker container + 3-tier in-code `CommandPolicy`
- **Path Security**: `PathGuard` blocking `.env`, credentials, and `../` traversal
- **Verification**: AST `TestIntegrityGuard` (blocks deleted tests & fake assertions); a Red->Green TDD coordinator exists in `aegis_os/verification/tdd.py` as a library component and is not yet exposed as a CLI flag.
- **Rollback & Rewind**: Dual rollback restoring both SQLite state (`.aegis/checkpoints.db`) and git files
- **Cross-Mission Memory**: SQLite episodic memory + BM25 convention retrieval

### Tech stack
Python 3.11/3.12 · FastAPI + Uvicorn · LangChain (OpenAI-compatible client) against NVIDIA NIM · SQLite / PostgreSQL (`psycopg`) · React 19 + TypeScript + Vite + three.js.

### Project layout

| Path | What lives there |
| :--- | :--- |
| `aegis_os/pr_pilot.py`, `pr_pilot_store.py` | PR Pilot analyze/execute pipeline and run-history storage |
| `aegis_os/api.py` | FastAPI app: PR Pilot endpoints, Mission Control REST + WebSocket API, UI hosting |
| `aegis_os/agents/` | Role agents: `cto`, `dev`, `qa`, `sec`, `ops` |
| `aegis_os/orchestration/` | Adaptive DAG supervisor, planner, failure ledger, invariants, autonomy modes |
| `aegis_os/kernel/` | LLM provider routing, state machine, checkpoints, loop guard, events |
| `aegis_os/sandbox/` | Docker / subprocess sandboxes, `CommandPolicy`, `PathGuard`, quotas |
| `aegis_os/verification/` | Baseline-first checks, `TestIntegrityGuard`, reviewer, TDD, workspace audit |
| `aegis_os/security/` | Secret redactor and security scanners |
| `aegis_os/intelligence/`, `memory/` | BM25 search, repo map, explorer, episodic memory |
| `aegis_os/timetravel/`, `tracing/` | Rewind / rollback, step tracing and zero-LLM replay |
| `aegis_os/cli/` | The `aegis` command-line interface |
| `web/` | PR Pilot UI source (React + Vite + TypeScript); builds into `aegis_os/static/` |
| `eval/` | `AegisJudge` benchmark harness and the 34-task golden dataset |
| `tests/` | Unit and integration tests |
| `docs/` | Architecture, decisions (ADRs), evaluation, and demo docs |

---

## ⚠️ Safe-Use Notes

Budgets are bounded and configured in `aegis.toml` (e.g. `max_tokens = 1500000`, `max_wall_seconds = 7200.0`, with role context limits and no-cost-cap default). Do not commit `.env`, `.aegis/`, `.mypy_cache/`, `.venv/`, `workspaces/`, provider tokens, or repository credentials. Review generated patches against the target repository before merging: PR Pilot's analysis is AI-generated and has not been run against the project's own test suite (the execute step only syntax-checks changed Python files).

---

## 📖 CLI Command Reference

| Subcommand | Description | Example |
| :--- | :--- | :--- |
| `server` | Launch PR Pilot & AegisOS API server | `aegis server --port 8000` |
| `pr-pilot` | Analyze a GitHub issue, draft a patch, generate a PR guide | `aegis pr-pilot https://github.com/OWASP/OpenCRE/issues/1215 -u <github-username>` |
| `run` | Launch autonomous closed-loop mission | `aegis run "Fix off-by-one bug" --strategy adaptive` |
| `doctor` | Pre-flight system and key diagnostics | `aegis doctor` |
| `config` | Validate and inspect `aegis.toml` | `aegis config check` |
| `chat` | Interactive pairing shell with codebase tools | `aegis chat` |
| `replay` | Replay mission step-by-step (0 LLM calls) | `aegis replay mission-123 --speed 0.2` |
| `rewind` | Time-travel rollback to step N (state + files) | `aegis rewind 4` |
| `rollback` | Roll back specific session to step N | `aegis rollback mission-123 2` |
| `status` | Inspect past missions and step traces | `aegis status` |
| `audit` | Run static security scan on target | `aegis audit -t aegis_os/` |
| `test` | Run QA test verification with diagnosis | `aegis test -t tests/` |
| `benchmark` | Run the AegisJudge evaluation suite | `aegis benchmark run` |

`aegis run` also accepts `--mode {plan,supervised,auto}` (autonomy level), `--issue <url>` (ingest the goal from a GitHub issue), `--max-repairs`, `--max-steps`, and `--unsafe-local`; run `aegis <subcommand> --help` for the full list.

---

## 🔌 API Overview

Interactive docs are served at `/docs` (FastAPI/OpenAPI) when the server is running.

| Endpoint | Purpose |
| :--- | :--- |
| `POST /api/pr-pilot/analyze` | Analyze an issue and return analysis, patch, tests, PR guide, and PR text |
| `POST /api/pr-pilot/execute` | Clone, patch, verify, commit, and (optionally) open the PR |
| `GET /pr-pilot` | Serves the PR Pilot UI (`/` redirects here) |
| `GET /api/missions`, `POST /api/missions` | List and launch missions |
| `GET /api/missions/{id}/steps` · `/trace` · `/diff` | Inspect a mission's steps, trace, and diff |
| `POST /api/missions/{id}/pause` · `/resume` · `/cancel` | Control a running mission |
| `GET /api/stats`, `GET /api/memory`, `GET /api/approvals` | Aggregate stats, memory, and pending approvals |
| `WS /api/events` | Live event stream |

---

## 📚 Documentation Index

- [Architecture Technical Blueprint](docs/ARCHITECTURE.md)
- [Security Policy & Threat Model](SECURITY.md)
- [v2.1.1 Real-Agent Upgrade Notes](docs/REAL_AGENT_UPGRADE.md)
- [Phase 0 Benchmark Baseline](docs/BASELINE.md)
- [Benchmark Results & Ablation Analysis](docs/RESULTS.md)
- [Evaluation & Dataset Methodology](docs/EVAL.md)
- [End-to-End Mission Demo & PR Artifact](docs/DEMO.md)
- [Architecture Decision Records (ADRs 0001–0014)](docs/DECISIONS.md)
- [Phase 0 Architectural Audit](docs/AUDIT.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

---

## 📄 License

AegisOS is licensed under the [MIT License](LICENSE).
