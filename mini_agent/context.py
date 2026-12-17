"""Packs the most useful context into a fixed token budget."""

from .indexer import Chunk

MAX_LISTED_FILES = 200


def estimate_tokens(text: str) -> int:
    # Rough rule of thumb: ~4 characters per token.
    return max(1, len(text) // 4)


def _code_block(title: str, body: str) -> str:
    return f"### {title}\n```\n{body}\n```"


def build_context(
    task: str,
    hits: list[tuple[float, Chunk]],
    file_list: list[str],
    pinned: dict[str, str] | None = None,
    budget_tokens: int = 6000,
) -> str:
    """Priority: task > pinned files > retrieved chunks (best first) > file list."""
    task_part = f"## Task\n{task}"
    used = estimate_tokens(task_part)
    sections = []

    included = set()
    for path, text in (pinned or {}).items():
        block = _code_block(f"{path} (full file)", text)
        cost = estimate_tokens(block)
        if used + cost <= budget_tokens:
            sections.append(block)
            used += cost
            included.add(path)

    # Pinned files that didn't fit still get their best chunks.
    for _, chunk in hits:
        if chunk.path in included:
            continue
        block = _code_block(f"{chunk.path} (lines {chunk.start}-{chunk.end}, {chunk.name})", chunk.text)
        cost = estimate_tokens(block)
        if used + cost <= budget_tokens:
            sections.append(block)
            used += cost

    listed = file_list[:MAX_LISTED_FILES]
    files_part = "## Repository files\n" + "\n".join(listed)
    if len(file_list) > len(listed):
        files_part += f"\n... and {len(file_list) - len(listed)} more"
    if used + estimate_tokens(files_part) <= budget_tokens:
        sections.insert(0, files_part)

    return "\n\n".join(["## Relevant code"] + sections + [task_part])
