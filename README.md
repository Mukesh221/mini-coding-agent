# mini-coding-agent

A toy AI coding assistant (think "tiny Cursor / Claude Code") built to make the
HLD discussion concrete. Pure Python standard library, no dependencies.

It runs one loop:

```
retrieve  ->  generate  ->  apply  ->  validate  ->  review
(BM25)       (LLM)         (diffs)    (sandbox)     (you)
                 ^                         |
                 +---- errors fed back ----+   (up to N attempts)
```

See [SCOPE.md](SCOPE.md) for everything from the design that is **not** built here.

## Quick start (offline demo)

The demo uses a scripted mock LLM. Its first answer is wrong on purpose so you can
watch the validate-and-retry loop.

```powershell
Copy-Item examples\calculator $env:TEMP\calc-demo -Recurse
python -m mini_agent "divide is broken and should reject zero" `
    --repo $env:TEMP\calc-demo --test "python -m unittest" `
    --llm mock:examples\mock_responses.txt
```

## Using a real model

Any OpenAI-compatible endpoint works (OpenAI, Ollama, LM Studio, vLLM, ...).

```powershell
$env:OPENAI_API_KEY = "..."                         # not needed for local Ollama
$env:OPENAI_BASE_URL = "https://api.openai.com/v1"  # or http://localhost:11434/v1
$env:MINI_AGENT_MODEL = "gpt-4o-mini"
python -m mini_agent "add a multiply function with tests" --repo path\to\repo --test "python -m pytest"
```

Useful flags:

| Flag | Purpose |
|---|---|
| `--search-only` | Show which code chunks retrieval picks, then exit |
| `--file PATH` | Always include a whole file in the prompt (like `@file`) |
| `--budget N` | Context token budget (default 6000) |
| `--max-attempts N` | Validation retries (default 3) |
| `--yes` | Auto-approve the final diff (demos only) |

## How it maps to the design

| Requirement | Module | What the toy does |
|---|---|---|
| 1. Indexing | `indexer.py` | Python split by function/class (via `ast`), other files in 40-line windows. Re-chunks only files whose SHA-256 changed. Skips `.git`, `node_modules` and secret files. |
| 2. Context | `retrieval.py`, `context.py` | BM25 keyword search with camelCase/snake_case splitting. Packs pinned files, then top chunks, then the file list into a token budget. |
| 3. Generation | `llm.py`, `agent.py` | One chat call per attempt, with SEARCH/REPLACE edit blocks as the output format. Retries with backoff on 429/5xx. |
| 4. Fast apply | `apply.py` | Exact match, then whitespace-tolerant match with re-indent. Rejects ambiguous matches. Hash check before writing catches files you edited meanwhile. Preserves CRLF. |
| 5. Validation | `sandbox.py` | Copies the repo to a temp dir, applies the changes there, runs your test command with a timeout and secret env vars removed. |
| 6. Human-in-the-loop | `agent.py` | Shows a unified diff and writes only after you say yes. Asks before running unknown commands. |
| 7. Security | `permissions.py`, `apply.py` | Allow/ask/deny command policy, blocks `;`, `&&`, pipes and redirects. Edits can't escape the repo or touch secret files. Prompt tells the model repo content is data. |
| 8. Reliability | `llm.py` | Retries with exponential backoff and jitter. |

## Layout

```
mini_agent/      the agent (~750 lines)
tests/           unit + end-to-end tests (mock LLM, real sandbox run)
examples/        buggy calculator repo + scripted mock responses
```

## Tests

```powershell
python -m unittest discover -s tests
```
