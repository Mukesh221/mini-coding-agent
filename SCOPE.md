# What this toy does NOT implement

This project is the "interview / toy demo" scope (~750 lines). The full design we
discussed is closer to a production system of hundreds of thousands of lines. Below
is what was deliberately left out, grouped by requirement, with what a real system
would do instead.

## 1. Codebase indexing

| Not built | Production approach |
|---|---|
| Semantic (embedding) search | Embed chunks with a code embedding model and store them in a vector DB (pgvector, Qdrant, Turbopuffer). |
| Multi-language AST chunking | tree-sitter grammars for every language. The toy only parses Python; everything else uses 40-line windows. |
| Symbol / dependency graph | LSP or ctags to build "defined in / called by / imports" edges for graph-neighbor retrieval. |
| Merkle-tree sync | Folder-level hashes so client and server compare a root hash and walk only changed branches. The toy does a flat per-file hash compare, in memory. |
| Persistent index | Index on disk or server, shared across sessions. The toy rebuilds it on every run. |
| File watcher | Re-index on save via filesystem events. |
| `.gitignore` support | The toy uses a fixed ignore list. |
| Cross-user dedup | Content-hash caching so forks and branches reuse existing embeddings. |
| Privacy-preserving index | Embeddings plus obfuscated paths on the server, raw code kept on the client. |

## 2. Context management

| Not built | Production approach |
|---|---|
| Hybrid retrieval | Vector + BM25 + graph results merged together. The toy uses BM25 only. |
| Reranker | Cross-encoder rescoring of the top ~100 candidates. |
| Query rewriting | LLM expands "fix login" into auth / session / token terms. |
| Agentic retrieval | Model calls `search`, `read_file`, `find_references` tools in a loop. The toy retrieves once, upfront. |
| Real tokenizer | tiktoken or equivalent. The toy estimates 4 chars per token. |
| Editor signals | Cursor position, open tabs, recent edits, repo rule files. |
| Conversation memory | Multi-turn chat with summarization of old turns. |
| Prompt caching | Stable prefix ordering so the provider's KV cache is reused. |

## 3. Code generation & editing

| Not built | Production approach |
|---|---|
| Inline (Tab) completion | Small fine-tuned FIM model, p95 < 300 ms, debounce and cancel on keystroke. |
| Chat UI | IDE side panel with streaming responses. |
| IDE integration of any kind | VS Code extension / fork. The toy is a CLI. |
| Planning step | Separate "plan which files to touch" call before editing. |
| Model routing | Small/fast vs. large/smart model per request type. |

## 4. Fast edit application

| Not built | Production approach |
|---|---|
| Streaming | Parse and show hunks while tokens arrive. The toy waits for the full reply. |
| Apply model | Small model plus speculative decoding to merge "lazy" edits at ~1000 tok/s. |
| 3-way merge | Merge base, user and AI versions when the file changed. The toy just refuses (stale-file error). |
| Per-file locks | Prevent parallel agents from editing the same file. |
| Similarity-based fuzzy match | Levenshtein / diff-match-patch. The toy only tolerates whitespace differences. |

## 5. Code validation

| Not built | Production approach |
|---|---|
| Real isolation | Docker, gVisor or Firecracker microVM. **The toy's "sandbox" is just a temp directory: the test command runs as you, with full network and filesystem access.** |
| Network blocking | No egress by default, allowlist for package registries. |
| Resource limits | CPU / memory / process caps. The toy only has a timeout. |
| Warm pools & copy-on-write | Pre-built containers with dependencies, overlayfs instead of a full copy. |
| Affected-test selection | Run only tests that depend on changed files. The toy runs the whole command. |
| Separate lint / typecheck stages | LSP diagnostics first (cheapest), then build, then tests. |

## 6. Human-in-the-loop

| Not built | Production approach |
|---|---|
| Per-hunk accept / reject | The toy is all-or-nothing for the whole changeset. |
| Checkpoints & undo | Snapshot before each agent step, roll back to any point. |
| Model-proposed commands | The model can't run commands at all here; only your `--test` command runs. |
| Configurable policy | Per-user / per-org allowlists in a config file. |
| Audit log | Record of every approved command and applied change. |

## 7. Security & privacy

| Not built | Production approach |
|---|---|
| Secret scanning of content | Regex + entropy detection (gitleaks-style) to redact secrets before prompts. The toy only skips well-known secret **file names**. |
| Robust prompt-injection defense | Mark untrusted content, enforce tool permissions in code, require approval for risky actions. The toy has one line in the system prompt. |
| Custom ignore files | `.cursorignore` / org-level file access policies. |
| Data retention controls | Zero-retention agreements, privacy mode, per-tenant encryption. |
| Multi-tenancy & auth | Tenant isolation, authentication, authorization on every retrieval. |

Note: the command policy uses a parsed allowlist and blocks shell metacharacters,
but it is a demo-grade allowlist, not a security boundary.

## 8. Scalability & reliability

| Not built | Production approach |
|---|---|
| Backend service | Stateless API gateway and orchestrator behind a load balancer, autoscaled. |
| Queues | Async indexing jobs (Kafka / SQS) and a worker pool. |
| Session store | Redis / DB so any node can serve any request. |
| Multi-provider fallback | Router with circuit breakers across providers and self-hosted models. The toy has one endpoint with retries. |
| Graceful degradation | Smaller model, then local-only completion, when LLMs are down. |
| Rate limits & quotas | Per-user token buckets. |
| Observability | p50/p95/p99 latency, TTFT, acceptance rate, cost per request, tracing. |
| Concurrency | The toy handles one user and one request at a time. |

## Natural next steps if you extend it

1. Add embeddings and hybrid retrieval (biggest quality jump).
2. Give the model tools (`read_file`, `search`) for agentic retrieval.
3. Stream responses and apply hunks as they arrive.
4. Run validation in Docker with `--network none`.
5. Add per-hunk review and checkpoints.
