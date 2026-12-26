<div align="center">

# PR Pilot · AegisOS

**Paste a GitHub issue. Get the cause, a patch, a test, a git checklist and the pull request text, all readable before anything is sent.**

[![Live demo](https://img.shields.io/badge/Live_demo-PR_Pilot-f5a623?style=for-the-badge&logo=render&logoColor=white)](https://aegisos-voyv.onrender.com/pr-pilot)
[![CI](https://github.com/saicharan-r02/AegisOS/actions/workflows/ci.yml/badge.svg)](https://github.com/saicharan-r02/AegisOS/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11_%7C_3.12-3776ab?logo=python&logoColor=white)](pyproject.toml)
[![React](https://img.shields.io/badge/React-19-149eca?logo=react&logoColor=white)](web/package.json)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

<a href="docs/media/pr-pilot-demo.mp4">
  <img src="docs/media/pr-pilot-demo.gif" alt="PR Pilot demo: an issue link goes in, then the analysis, patch, tests, checklist and pull request text appear, and the fix is committed" width="800">
</a>

![Watch the full-quality video](docs/media/pr-pilot-demo.mp4) ·
[Screenshots](#screenshots) ·
[How it works](#how-it-works) ·
[Quickstart](#quickstart) ·
[Deploy](#deploy) ·
[Limits](#what-to-check-yourself)

</div>

---

## Why PR Pilot

Contributing to an unfamiliar repository takes a lot of work before the first line of code: finding the right file, understanding the bug, and getting the git steps right. PR Pilot does that preparation and shows its work, so you stay the one who decides what gets sent.

| You get | What it is |
| :--- | :--- |
| **Analysis** | Summary, root cause, fix plan, affected files, risks and questions for the maintainers |
| **Patch** | A diff built from the repository's real files, ready for `git apply` |
| **Test** | A regression test to read and run |
| **Checklist** | Every git command from fork to pull request, filled in with your username |
| **Pull request** | Editable title, description, commit message and branch name |
| **Warnings** | Reasons not to send it yet (see below) |

### It warns you before you embarrass yourself

- The issue is closed, assigned to someone else, labelled for maintainers, or blocked by another issue.
- The test has no assertions, so it could never fail.
- A GitHub Actions workflow uses an action that does not exist.
- A Python change uses a name it never imports. PR Pilot adds the import when it can, and otherwise asks the model again.
- The pull request text leaves **Testing** unticked, because nothing has been tested yet.

## Screenshots

| Front page: drag the needle | Stitched |
| :---: | :---: |
| ![Front page with torn code and a needle](docs/images/pr-pilot-01-home.png) | ![The same code after stitching](docs/images/pr-pilot-02-stitched.png) |
| **Working on an issue** | **Result and warnings** |
| ![Analysis in progress](docs/images/pr-pilot-03-analyzing.png) | ![Analysis with a warning about the test](docs/images/pr-pilot-04-results.png) |
| **Patch** | **Run the fix** |
| ![Diff of the proposed change](docs/images/pr-pilot-05-patch.png) | ![The change committed on the server](docs/images/pr-pilot-06-run.png) |
| **Git checklist** | **Pull request text** |
| ![Ten step checklist](docs/images/pr-pilot-07-checklist.png) | ![Editable pull request text](docs/images/pr-pilot-08-pr-text.png) |

<details>
<summary>Light theme and phone layout</summary>
<br>

| Light theme | Phone |
| :---: | :---: |
| ![Light theme](docs/images/pr-pilot-09-light.png) | <img src="docs/images/pr-pilot-10-mobile.png" alt="Phone layout" width="260"> |

</details>

The result screens and the video show the running app working on the files of [OWASP/OpenCRE](https://github.com/OWASP/OpenCRE). The model's answer is a recorded example, so they can be reproduced without an API key. Its test has no assertions, which is why the warning appears. The torn code on the front page is a built-in sample.

## How it works

```mermaid
flowchart LR
    A[Issue link] --> B[Read the issue<br>from GitHub]
    B --> C[Read up to 3<br>source files]
    C --> D[Model proposes<br>edits]
    D --> E{Edits match<br>the files?}
    E -- no --> D
    E -- yes --> F[Build the diff<br>and run checks]
    F --> G[You read it]
    G --> H[Run the fix:<br>branch, apply, commit, PR]
```

1. **Read.** The server reads the issue and the files it names (`POST /api/pr-pilot/analyze`).
2. **Propose.** The model, served by NVIDIA NIM, answers with exact "find and replace" edits. It does not write diff syntax.
3. **Build.** The server applies the edits to the real file contents and produces the diff itself. If an edit does not match, it asks once more.
4. **Check.** It looks for the problems listed above.
5. **Run the fix** (optional, `POST /api/pr-pilot/execute`). It shallow-clones into `workspaces/`, creates the branch, applies the patch, checks that changed Python files parse, commits, and opens the pull request if a token and your fork are available. **It does not run the project's tests.**

| Status after Run the fix | Meaning |
| :--- | :--- |
| `PR_OPENED` | Pushed to your fork and opened the pull request. Needs `GITHUB_TOKEN` and your GitHub username. |
| `COMMITTED_LOCAL` | Committed on a local branch. No pull request was opened. |
| `NO_CHANGES` | The patch did not apply, so nothing was committed. |

## Quickstart

You need Python 3.11 or 3.12, Node.js 20.19+ or 22.12+, git, and a free [NVIDIA API key](https://build.nvidia.com).

**Windows (PowerShell)**

```powershell
git clone https://github.com/saicharan-r02/AegisOS.git
cd AegisOS
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -e .
copy .env.example .env      # skip this if you already have a .env
notepad .env                # set NVIDIA_API_KEY and GITHUB_TOKEN
cd web
npm install
npm run build
cd ..
python -m aegis_os server --port 8000
```

**macOS or Linux**

```bash
git clone https://github.com/saicharan-r02/AegisOS.git
cd AegisOS
python -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt && python -m pip install -e .
cp -n .env.example .env     # then set NVIDIA_API_KEY and GITHUB_TOKEN
(cd web && npm install && npm run build)
python -m aegis_os server --port 8000
```

Open <http://127.0.0.1:8000/pr-pilot> and paste an issue link.

## Configuration

| Variable | Needed | Purpose |
| :--- | :---: | :--- |
| `NVIDIA_API_KEY` | Yes | Calls the model |
| `GITHUB_TOKEN` | Recommended | Higher GitHub rate limit (without it, 60 requests an hour) and opening pull requests |
| `NVIDIA_BASE_URL` | No | Another OpenAI-compatible endpoint for NIM |
| `DATABASE_URL` | No | PostgreSQL for run history. Empty means a local SQLite file |
| `AEGIS_PR_PILOT_KEEP_WORKSPACES` | No | Clones to keep in `workspaces/` (default 5) |
| `AEGIS_PR_PILOT_ANALYZE_PER_MINUTE` | No | Analyses per visitor per minute (default 20) |
| `AEGIS_PR_PILOT_TOKEN` | No | Lets API clients on other machines call Run the fix |
| `AEGIS_API_TOKEN` | No | Requires the `X-Aegis-Token` header on `/api/*` |

Never commit `.env`.

## Security

- **Run the fix** acts with the server's GitHub token, so the web page offers it only on the machine that runs the server. A public deployment shows results only.
- Patches that write outside the clone are rejected.
- A visitor's requests are rate limited.
- Do not paste secrets or private code into a hosted instance.

See [SECURITY.md](SECURITY.md) for the threat model of the wider runtime.

## Run history

Each analysis and fix is saved as one row in `pr_pilot_runs`. Locally this is `.aegis/pr_pilot.db`. On a host that wipes its disk, such as Render's free plan, set `DATABASE_URL` to a PostgreSQL database, for example the pooled connection string from [Neon](https://neon.com). Saving happens in the background, so a slow database does not slow the page.

## Deploy

**Render** (used by the [live demo](https://aegisos-voyv.onrender.com/pr-pilot)): choose **New → Blueprint**, connect the repository, and set `NVIDIA_API_KEY`, `GITHUB_TOKEN` and `DATABASE_URL` when asked. [`render.yaml`](render.yaml) builds the [`Dockerfile`](Dockerfile) and health-checks `/healthz`. A free instance sleeps when idle, so the first request can take about a minute.

**Docker Compose**

```bash
docker compose up --build
```

## API

Interactive documentation is at `/docs` while the server runs.

```bash
curl -X POST http://127.0.0.1:8000/api/pr-pilot/analyze \
  -H "Content-Type: application/json" \
  -d '{"issue_url": "https://github.com/owner/repo/issues/123", "github_username": "you"}'
```

| Endpoint | Purpose |
| :--- | :--- |
| `POST /api/pr-pilot/analyze` | Analysis, patch, test, checklist, pull request text and warnings |
| `POST /api/pr-pilot/execute` | Clone, patch, commit and open the pull request |
| `GET /pr-pilot` | The web app |
| `GET /api/missions`, `POST /api/missions` | List and start runtime missions |
| `WS /api/events` | Live runtime events |

## Development

```bash
python -m pip install pytest pytest-asyncio anyio hypothesis ruff
python -m pytest tests -q
ruff check aegis_os tests

cd web
npm run lint && npm test && npm run build
```

For hot reload, run the server and then `npm run dev` inside `web/`.

**Stack:** Python, FastAPI, LangChain (OpenAI-compatible client), NVIDIA NIM, SQLite or PostgreSQL, React 19, TypeScript, Vite.

| Path | What is there |
| :--- | :--- |
| `aegis_os/pr_pilot*.py` | Analysis, patch building, checks and run history |
| `aegis_os/api.py` | FastAPI app and web hosting |
| `aegis_os/integrations/` | GitHub client |
| `web/` | React app, built into `aegis_os/static/` |
| `aegis_os/agents`, `orchestration`, `sandbox`, `verification` | The AegisOS agent runtime |
| `eval/`, `tests/`, `docs/` | Benchmark, tests and design documents |

## The AegisOS runtime

PR Pilot ships with a command-line agent runtime that runs missions in a sandbox, with checkpoints and rollback. Build the sandbox image once:

```bash
docker build -f Dockerfile.sandbox-python -t aegis-sandbox-python:latest .
aegis doctor
aegis run "Fix the off-by-one bug" --strategy adaptive
```

| Command | What it does |
| :--- | :--- |
| `aegis pr-pilot <issue-url> -u <username>` | PR Pilot from the terminal |
| `aegis run "<goal>"` | Start a mission |
| `aegis status` · `replay` · `rewind` · `rollback` | Inspect and undo missions |
| `aegis audit` · `test` · `benchmark run` | Security scan, tests and evaluation |

More: [Architecture](docs/ARCHITECTURE.md) · [Decisions](docs/DECISIONS.md) · [Evaluation](docs/EVAL.md) · [Results](docs/RESULTS.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

## What to check yourself

PR Pilot prepares a contribution. It does not replace your judgement.

- The model reads only a few files, so it can miss how the rest of the project works.
- Nothing is run against the project's tests. Run them before you open a pull request.
- Read the test and confirm that it fails without the patch.
- A warning-free result is not proof of a correct fix.
- Follow the project's contributing rules, including its policy on AI-assisted work.

## License

[MIT](LICENSE)
