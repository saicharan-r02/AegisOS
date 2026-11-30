<div align="center">

# 🛡️ AegisOS — PR Pilot & Autonomous Engineering Runtime
### From GitHub issue to merged-ready PR, backed by a guarded multi-agent runtime

[![CI](https://github.com/saicharan-r02/AegisOS/actions/workflows/ci.yml/badge.svg)](https://github.com/saicharan-r02/AegisOS/actions/workflows/ci.yml)
[![Live Demo](https://img.shields.io/badge/Live_Demo-PR_Pilot-00d2ff?style=for-the-badge&logo=render&logoColor=white)](https://aegisos-voyv.onrender.com/pr-pilot)
[![Version](https://img.shields.io/badge/Version-2.1.1-00d2ff?style=for-the-badge)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-4a7fdb?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![Security Policy](https://img.shields.io/badge/Security-In--Code_Sandboxed-d942ff?style=for-the-badge&logo=shield)](SECURITY.md)
[![License](https://img.shields.io/badge/License-MIT-f5b731?style=for-the-badge)](LICENSE)

<p align="center">
  <strong>AegisOS</strong> pairs the interactive <strong>PR Pilot</strong> web interface with a guarded engineering runtime that analyzes GitHub issues, drafts patches and PR guides, and executes branch creation, patching, local verification, commits, and pull requests.
</p>

<p align="center">
  🌐 <strong>Live Deployment:</strong> <a href="https://aegisos-voyv.onrender.com/pr-pilot">https://aegisos-voyv.onrender.com/pr-pilot</a>
</p>

[Live Demo](https://aegisos-voyv.onrender.com/pr-pilot) ·
[How PR Pilot Works](#-how-pr-pilot-works) ·
[Screenshots](#-pr-pilot-in-action) ·
[Quickstart](#-quickstart-in-60-seconds) ·
[Architecture & Security](#-architecture--security) ·
[CLI Reference](#-cli-command-reference) ·
[Documentation](#-documentation-index)

</div>

---

## 🛩️ How PR Pilot Works

Try the hosted app at **[https://aegisos-voyv.onrender.com/pr-pilot](https://aegisos-voyv.onrender.com/pr-pilot)** (Render free tier may take a few seconds to wake on first request), or launch locally with `aegis server --port 8000` and open `http://127.0.0.1:8000` (or `/pr-pilot`):

1. **Paste a GitHub Issue URL** (plus your optional GitHub username and any extra code or logs).
2. **Analyze & solve issue** (`POST /api/pr-pilot/analyze`): Fetches the issue from GitHub, diagnoses the root cause via NVIDIA NIM (`ProviderRouter`), and generates four tabs:
   - **Analysis**: Issue classification, summary, root cause, likely affected files, fix plan, risks, and maintainer questions.
   - **Solution**: Proposed patch / diff and verification tests.
   - **PR Guide**: 10-step Git workflow personalized with your GitHub username, branch name, and commit commands.
   - **PR Text**: Ready-to-copy PR title, description, commit message, and branch name.
3. **Execute Autonomous Fix & Open PR via AegisOS** (`POST /api/pr-pilot/execute`): Shallow-clones the repo into `workspaces/`, checks out the fix branch, applies the drafted patch, runs syntax checks, commits locally (`COMMITTED_LOCAL`), and opens the GitHub PR (`PR_OPENED`) when `GITHUB_TOKEN` and your fork are configured.

```bash
curl -X POST http://127.0.0.1:8000/api/pr-pilot/analyze \
  -H "Content-Type: application/json" \
  -d '{"issue_url": "https://github.com/OWASP/OpenCRE/issues/1215", "github_username": "saicharan-r02"}'
```

> **Note on API Authentication**: `AEGIS_API_TOKEN` is optional; when set in `.env`, `/api/*` requires the `X-Aegis-Token` header; the `/api/events` WebSocket, `/docs`, and static pages are exempt.

---

## 📸 PR Pilot in Action

### 1. Issue Input & Pipeline Overview
Paste any GitHub issue URL (with optional username, logs, or relevant code) to trigger automated fetching and root-cause analysis.

![PR Pilot Home UI](docs/images/01-pr-pilot-home.png)

### 2. Analysis Tab
Classifies the issue (`BUG`, `EASY`), summarizes the problem, pinpoints the root cause and affected files, and outlines a concrete fix plan and potential risks.

![PR Pilot Analysis Tab](docs/images/02-analysis-tab.png)

### 3. Solution Tab
Generates a unified patch diff alongside unit tests ready to copy or apply autonomously.

![PR Pilot Solution Tab](docs/images/03-solution-tab.png)

### 4. PR Guide Tab
Walks through a 10-step Git workflow—forking, cloning, branching, applying the patch, testing, committing, and opening the PR—customized to your repository and username.

![PR Pilot PR Guide Tab](docs/images/04-pr-guide-tab.png)

### 5. PR Text Tab
Provides a ready-to-copy PR title, structured PR description, commit message, and branch name.

![PR Pilot PR Text Tab](docs/images/05-pr-text-tab.png)

### 6. Autonomous Execution via AegisOS
Clones the target repository into `workspaces/`, checks out the fix branch, applies the patch, runs syntax verification (`py_compile exit=0`), commits locally (`COMMITTED_LOCAL`), and opens a PR when `GITHUB_TOKEN` is configured.

![PR Pilot Autonomous Execution](docs/images/06-autonomous-execution.png)

---

## 🚀 Quickstart in 60 Seconds

### 1. Installation & Environment
```powershell
git clone https://github.com/saicharan-r02/AegisOS.git
cd AegisOS

python -m venv .venv
.\.venv\Scripts\activate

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
The web UI is a Vite + React + TypeScript app in `web/`. Node.js 20+ is required. The build writes to `aegis_os/static/`, which is generated and git-ignored.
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

**UI development:** run `aegis server --port 8000` in one terminal and `npm run dev` inside `web/` in another. Vite serves the app on `http://localhost:5173` with hot reload and proxies `/api` to the API server. `npm run lint` and `npm run build` type-check and lint the UI; the Docker image and CI run the same build.

**Container & Render deployment:** `Dockerfile`, `docker-compose.yml`, and `render.yaml` are included for containerized hosting. `Dockerfile` builds `web/` in a `node:22-alpine` stage and serves the compiled UI + FastAPI runtime on port `8000`.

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

## 🧠 Architecture & Security

- **Execution Safety**: Hardened Docker container + 3-tier in-code `CommandPolicy`
- **Path Security**: `PathGuard` blocking `.env`, credentials, and `../` traversal
- **Verification**: AST `TestIntegrityGuard` (blocks deleted tests & fake assertions); a Red->Green TDD coordinator exists in `aegis_os/verification/tdd.py` as a library component and is not yet exposed as a CLI flag.
- **Rollback & Rewind**: Dual rollback restoring both SQLite state (`.aegis/checkpoints.db`) and git files
- **Cross-Mission Memory**: SQLite episodic memory + BM25 convention retrieval

---

## ⚠️ Safe-Use Notes

Budgets are bounded and configured in `aegis.toml` (e.g. `max_tokens = 1500000`, `max_wall_seconds = 7200.0`, with role context limits and no-cost-cap default). Do not commit `.env`, `.aegis/`, `.mypy_cache/`, `.venv/`, `workspaces/`, provider tokens, or repository credentials. Review generated patches against the target repository before merging.

---

## 📖 CLI Command Reference

| Subcommand | Description | Example |
| :--- | :--- | :--- |
| `server` | Launch PR Pilot & AegisOS API server | `aegis server --port 8000` |
| `pr-pilot` | Analyze a GitHub issue, draft a patch, generate a PR guide | `aegis pr-pilot https://github.com/OWASP/OpenCRE/issues/1215 -u <github-username>` |
| `run` | Launch autonomous closed-loop mission | `aegis run "Fix off-by-one bug" --strategy adaptive` |
| `doctor` | Pre-flight system and key diagnostics | `aegis doctor` |
| `chat` | Interactive pairing shell with codebase tools | `aegis chat` |
| `replay` | Replay mission step-by-step (0 LLM calls) | `aegis replay mission-123 --speed 0.2` |
| `rewind` | Time-travel rollback to step N (state + files) | `aegis rewind 4` |
| `rollback` | Roll back specific session to step N | `aegis rollback mission-123 2` |
| `status` | Inspect past missions and step traces | `aegis status` |
| `audit` | Run static security scan on target | `aegis audit -t aegis_os/` |
| `test` | Run QA test verification with diagnosis | `aegis test -t tests/` |
| `benchmark` | Run AegisJudge evaluation suite | `aegis benchmark` |
| `config` | Validate and inspect `aegis.toml` configuration | `aegis config` |

---

## 📚 Documentation Index

- [Architecture Technical Blueprint](docs/ARCHITECTURE.md)
- [Security Policy & Threat Model](SECURITY.md)
- [v2.1.1 Real-Agent Upgrade Notes](docs/REAL_AGENT_UPGRADE.md)
- [Phase 0 Benchmark Baseline](docs/BASELINE.md)
- [Benchmark Results & Ablation Analysis](docs/RESULTS.md)
- [Evaluation & Dataset Methodology](docs/EVAL.md)
- [End-to-End Mission Demo & PR Artifact](docs/DEMO.md)
- [Architecture Decision Records (ADRs 0001–0011)](docs/DECISIONS.md)
- [Phase 0 Architectural Audit](docs/AUDIT.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

---

## 📄 License

AegisOS is licensed under the [MIT License](LICENSE).
