# AI-Native Code Reviewer & Debugger

An autonomous agent that watches GitHub repositories, analyses Pull Request code changes for **security vulnerabilities**, **logical errors**, and **test coverage gaps**, then posts high-quality inline review comments — powered by a configurable LLM (Ollama/Anthropic/OpenAI-compatible) and a suite of static analysis tools running in sandboxed Docker containers.

Supports **Python, Java, C++, Dart, JavaScript, TypeScript** out of the box.

---

## Architecture

```
GitHub PR Event
       |
       v
FastAPI Webhook Server (< 1s ack) ----> Redis Queue
                                            |
                                            v
                                  Celery Worker (solo pool)
                                    |
                                    | 1. Clone repo at PR HEAD SHA
                                    | 2. LangGraph Agent Loop:
                                    |    plan_tools -> run_tools -> analyse_with_llm -> finalise
                                    | 3. Post review with line-to-position mapping
                                    | 4. Cleanup cloned repo
                                    |
                         +----------+-----------+
                         |                      |
                   Docker Sandbox          LLM Provider
                   (tools run here)     (Ollama / Anthropic /
                                         OpenAI-compatible)
                   - Semgrep
                   - Bandit              Chunked analysis
                   - Ruff                with rolling summary
                   - Pylint              for large PRs
                   - cppcheck
                   - PMD
                   - dart analyze
                   - pytest + coverage
                         |
                         v
                GitHub PR Review API
                - Inline comments on correct diff positions
                - File-level findings in review body
                - Top-level review summary
                - Commit status check (pass / fail)
                - Auto-downgrade verdict on own PRs
```

## Key Features

| Feature | Details |
|---|---|
| **Multi-language support** | Python, Java, C++, Dart, JavaScript, TypeScript (extensible via tool registry) |
| **Multi-LLM provider** | Ollama (local), Anthropic (Claude), OpenAI-compatible (vLLM, LM Studio) — configurable via `.env` |
| **Chunked LLM analysis** | Large PRs are split into file chunks with rolling summaries, so even small models (llama3.2 3B) produce quality reviews |
| **Security scanning** | Semgrep (all langs), Bandit (Python), cppcheck (C++), PMD (Java) |
| **Style & logic linting** | Ruff, Pylint, dart analyze, cppcheck |
| **Test coverage** | pytest + Coverage.py with per-file missing-line reporting |
| **Smart line mapping** | Converts absolute file line numbers to GitHub diff positions for accurate inline comments |
| **Tool finding fallback** | If the LLM fails to generate comments, tool findings are posted directly (filtered for spurious results) |
| **Repo cloning** | Shallow-clones the PR at HEAD SHA so tools analyze real files, not just diffs |
| **Sandboxed execution** | Every tool runs inside a Docker container with network isolation, memory/CPU limits, and timeouts |
| **Crash recovery** | PostgreSQL-backed job state with checkpointing; Celery `acks_late` ensures re-delivery on crash |
| **Async processing** | Webhook responds in < 1s; Celery + Redis handles the minutes-long analysis asynchronously |
| **Own-PR safety** | Automatically downgrades `REQUEST_CHANGES` to `COMMENT` when reviewing your own PR |

## Tech Stack

- **Runtime**: Python 3.12, FastAPI, Celery, Redis
- **Agent**: LangGraph (state machine orchestration)
- **LLM**: Ollama (default, local), Anthropic Claude, or any OpenAI-compatible endpoint
- **Database**: PostgreSQL (async via SQLAlchemy + asyncpg)
- **Sandbox**: Docker with network isolation
- **Package manager**: uv

## Project Structure

```
ai-native-code-reviewer/
├── main.py                          # CLI entry point (server / worker / review)
├── code_reviewer/
│   ├── config.py                    # Pydantic settings from env vars
│   ├── models.py                    # SQLAlchemy models (ReviewJob, ReviewFinding)
│   ├── schemas.py                   # Pydantic schemas (PRDiff, ToolResult, ReviewResult)
│   ├── database.py                  # Async engine & session factory
│   ├── webhook/
│   │   └── server.py                # FastAPI webhook handler
│   ├── tasks/
│   │   ├── celery_app.py            # Celery configuration
│   │   └── worker.py                # Celery task (clone -> tools -> LLM -> post)
│   ├── github/
│   │   └── client.py                # GitHub API (diff fetch, line mapping, review post)
│   ├── sandbox/
│   │   └── docker_runner.py         # Docker container management
│   ├── tools/
│   │   ├── base.py                  # Abstract base tool
│   │   ├── registry.py              # Language -> tool mapping
│   │   ├── semgrep.py               # Multi-lang security analysis
│   │   ├── bandit_tool.py           # Python security linting
│   │   ├── ruff_tool.py             # Python fast linting
│   │   ├── pylint_tool.py           # Python deep linting
│   │   ├── cppcheck_tool.py         # C/C++ analysis
│   │   ├── dart_analyze_tool.py     # Dart analysis
│   │   ├── java_checkstyle_tool.py  # Java PMD analysis
│   │   └── coverage_tool.py         # pytest + coverage
│   ├── llm/
│   │   ├── base.py                  # Abstract LLM provider
│   │   ├── factory.py               # Provider factory (select by config)
│   │   ├── anthropic_provider.py    # Anthropic Claude
│   │   ├── ollama_provider.py       # Ollama (local models)
│   │   └── openai_compat_provider.py # OpenAI-compatible APIs
│   ├── agent/
│   │   ├── graph.py                 # LangGraph state machine + chunked analysis
│   │   └── prompts.py               # System, user, and continuation prompts
│   └── output/
│       └── reviewer.py              # Post review to GitHub
├── tests/                           # pytest test suite (65+ tests)
├── alembic/                         # Database migrations
├── .github/workflows/               # GitHub Actions CI trigger
├── Dockerfile                       # App image
├── Dockerfile.sandbox               # Sandbox image (all analysis tools)
├── docker-compose.yml               # Full local dev stack
└── pyproject.toml                   # uv / Python project config
```

## Quick Start

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) package manager
- Docker (for sandbox tool execution)
- Redis
- PostgreSQL
- Git (for repo cloning during reviews)

### 1. Clone & install

```bash
git clone https://github.com/your-username/ai-native-code-reviewer.git
cd ai-native-code-reviewer
uv sync
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your settings:

```bash
# --- GitHub (required) ---
GITHUB_TOKEN=ghp_your_personal_access_token
GITHUB_WEBHOOK_SECRET=your-webhook-secret

# --- LLM Provider (pick one) ---

# Option A: Ollama (free, local - recommended for dev)
LLM_PROVIDER=ollama
LLM_MODEL=llama3.2
OLLAMA_BASE_URL=http://localhost:11434

# Option B: Anthropic Claude (best quality)
# LLM_PROVIDER=anthropic
# LLM_MODEL=claude-sonnet-4-20250514
# ANTHROPIC_API_KEY=sk-ant-xxxxx

# Option C: OpenAI-compatible (vLLM, LM Studio, etc.)
# LLM_PROVIDER=openai_compatible
# LLM_MODEL=deepseek-coder
# OPENAI_COMPAT_BASE_URL=http://localhost:8080/v1

# --- LLM Tuning ---
LLM_MAX_TOKENS=4096
LLM_CONTEXT_WINDOW=128000    # Model context window in tokens
LLM_CHUNK_SIZE=3             # Files per LLM chunk (0 = no chunking)
```

> **GitHub token scopes**: Your PAT needs `repo` scope (for private repos) or `public_repo` + `pull_requests:write` (for public repos).

### 3. Start infrastructure

```bash
# Start Redis + PostgreSQL
docker compose up -d redis postgres
```

### 4. Build the sandbox Docker image

**This step is required.** The analysis tools (semgrep, bandit, ruff, pylint, etc.) run inside this container:

```bash
docker build -f Dockerfile.sandbox -t code-reviewer-sandbox:latest .
```

This builds an image containing:
- **Python tools**: semgrep, bandit, ruff, pylint, pytest, coverage
- **C/C++ tools**: cppcheck
- **Java tools**: PMD 7.0
- **Dart SDK** 3.3

The build takes around 5 minutes on first run (cached afterwards).

To verify the image was built:

```bash
docker images | grep code-reviewer-sandbox
```

### 5. Run database migrations

```bash
uv run alembic upgrade head
```

### 6. Start Ollama (if using local LLM)

```bash
# Install Ollama: https://ollama.com
ollama pull llama3.2
ollama serve  # runs on port 11434
```

> For better code review quality, consider a larger model: `ollama pull qwen2.5-coder:7b`

### 7. Run the server and worker

```bash
# Terminal 1: webhook server
uv run python main.py server

# Terminal 2: Celery worker
uv run python main.py worker
```

### 8. Expose the webhook (local dev)

Use [ngrok](https://ngrok.com) to get a public URL:

```bash
ngrok http 8000
```

Then configure a GitHub webhook on your repository:
- **URL**: `https://your-ngrok-url.ngrok.io/webhook/github`
- **Content type**: `application/json`
- **Secret**: same as `GITHUB_WEBHOOK_SECRET` in `.env`
- **Events**: select `Pull requests`

### One-off local review

```bash
uv run python main.py review --repo owner/repo --pr 42
```

### Via GitHub Actions

Add your LLM credentials (e.g. `ANTHROPIC_API_KEY`) to your repository secrets. The workflow at `.github/workflows/code-review.yml` triggers automatically on PRs.

---

## Running Tests

```bash
uv sync --dev
uv run pytest -v
```

---

## How Chunked Analysis Works

For large PRs, the LLM analysis is split into file-based chunks to stay within context limits and improve output quality:

```
PR with 9 files (LLM_CHUNK_SIZE=3):

Chunk 1/3: files[1-3] + their tool findings
  -> LLM returns comments_1 + summary_1

Chunk 2/3: summary_1 + comments_1 + files[4-6] + their tool findings
  -> LLM returns new comments_2 + updated summary_2

Chunk 3/3: summary_2 + all comments + files[7-9] + their tool findings
  -> LLM returns new comments_3 + final summary

Final: merge all comments (deduplicated), use worst verdict, use last summary
```

- **Small PRs** (files <= `LLM_CHUNK_SIZE`): Single LLM call, no chunking overhead
- **Large PRs**: Multiple focused calls with rolling context
- **Deduplication**: Comments keyed by `(file_path, line, title)` to prevent repeats
- **Verdict escalation**: `approve` < `comment` < `request_changes` — worst wins

Configure via `LLM_CHUNK_SIZE` in `.env` (default: 3, set to 0 to disable).

## How Line Mapping Works

GitHub's PR review API requires a `position` (line index within the diff patch), not an absolute file line number. The reviewer handles this automatically:

1. Parses each file's unified diff to build a `file_line -> diff_position` mapping
2. Comments with a valid diff position are posted as **inline annotations** on the correct line
3. Comments without a valid position (e.g. line not in diff) are folded into the **review body** under "Additional findings"

This prevents `422 Unprocessable Entity` errors from GitHub.

## How Tool Fallback Works

When the LLM returns zero comments (common with small models on large diffs), the system falls back to posting tool findings directly:

1. Filters out spurious results (`E902` file-not-found, `fatal` import errors)
2. Normalizes `/workspace/` Docker paths to relative GitHub paths
3. Posts findings in the review body with file and line context

---

## Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `GITHUB_TOKEN` | - | GitHub PAT with `repo` scope |
| `GITHUB_WEBHOOK_SECRET` | - | Webhook signature secret |
| `LLM_PROVIDER` | `ollama` | `ollama`, `anthropic`, or `openai_compatible` |
| `LLM_MODEL` | `llama3.2` | Model name for the chosen provider |
| `LLM_MAX_TOKENS` | `4096` | Max output tokens per LLM call |
| `LLM_CONTEXT_WINDOW` | `128000` | Model context window in tokens |
| `LLM_CHUNK_SIZE` | `3` | Files per LLM chunk (0 = no chunking) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `DATABASE_URL` | `postgresql+asyncpg://...` | PostgreSQL connection URL |
| `SANDBOX_IMAGE` | `code-reviewer-sandbox:latest` | Docker image for tool execution |
| `SANDBOX_TIMEOUT_SECONDS` | `120` | Max tool execution time |
| `SANDBOX_MEMORY_LIMIT` | `512m` | Docker memory limit per container |
| `SANDBOX_CPU_LIMIT` | `1.0` | Docker CPU limit per container |
| `SANDBOX_NETWORK_DISABLED` | `true` | Disable networking in sandbox |
| `SEVERITY_FAIL_THRESHOLD` | `high` | Minimum severity to fail the check |
| `MAX_COMMENTS_PER_REVIEW` | `25` | Cap on comments per review |

---

## Design Decisions

### 1. Agent Loop Design
The LangGraph state machine in `agent/graph.py` implements a structured 4-node pipeline with **smart short-circuiting** — small PRs (3 files or fewer, 50 additions or fewer) skip heavy tools like pylint and coverage, keeping review time under 30 seconds for trivial changes.

### 2. Sandboxed Tool Execution
Every tool runs inside a Docker container (`sandbox/docker_runner.py`) with:
- **Network isolation** (`network_disabled=True`) — no data exfiltration
- **Memory limits** (default 512MB) — prevents OOM attacks
- **CPU limits** (default 1 core) — fair scheduling
- **Hard timeouts** (default 120s) — kills runaway processes
- **Read-only workspace mount** — protects host filesystem

### 3. Crash-Resilient Job State
- **`acks_late=True`** in Celery ensures a job is re-delivered if the worker dies mid-processing
- **PostgreSQL checkpoint** stores intermediate state (`ReviewJob.checkpoint_data`) so a resumed job can skip already-completed steps
- **Idempotent task design** — the worker checks for existing `ReviewJob` records before creating duplicates
- **Automatic retries** with exponential backoff (max 2 retries)
- **Fresh DB engine per task** — prevents asyncpg connection pool conflicts across event loops

### 4. Chunked LLM Analysis
Small models (3B-7B) struggle with large diffs even when they fit in context. The chunked approach:
- Splits files into configurable chunks (default 3 files each)
- Passes a rolling summary + prior comments to each continuation call
- Deduplicates merged results by `(file_path, line, title)`
- Escalates verdict to worst across all chunks

### 5. Tool Finding Fallback
When the LLM returns zero comments (common with small models on large PRs), the system falls back to tool findings:
- Filters out spurious results (`E902` file-not-found, `fatal` import errors)
- Normalizes `/workspace/` Docker paths to relative paths
- Posts findings in the review body with file + line context

---

## Extending with New Languages

1. Add a `Language` enum value in `schemas.py`
2. Create a new tool in `code_reviewer/tools/` extending `BaseTool`
3. Set `supported_languages` to include your new `Language` enum value
4. Add the language extension mapping in `github/client.py` -> `EXTENSION_LANGUAGE_MAP`
5. Register the tool in `tools/registry.py` -> `TOOL_REGISTRY`
6. Add the tool binary/package to `Dockerfile.sandbox` and rebuild

## License

MIT
