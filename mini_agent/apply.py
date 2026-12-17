"""Parses SEARCH/REPLACE edit blocks and applies them safely."""

import difflib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .indexer import is_secret, sha256

SEARCH, DIVIDER, REPLACE = "<<<<<<< SEARCH", "=======", ">>>>>>> REPLACE"
LINE_RE = re.compile(r"[^\n]*\n|[^\n]+\Z")


@dataclass(frozen=True)
class Edit:
    path: str
    search: str
    replace: str


class ApplyError(Exception):
    pass


class StaleFileError(ApplyError):
    pass


# rel path -> (original text or None for new files, new text)
Changes = dict[str, tuple[str | None, str]]


def parse_edits(text: str) -> list[Edit]:
    edits, lines, i, path = [], text.splitlines(), 0, None
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped in (DIVIDER, REPLACE):
            raise ApplyError(f"stray '{stripped}' outside an edit block")
        if stripped == SEARCH:
            if not path:
                raise ApplyError("edit block has no file path on the line before it")
            search, i = _read_section(lines, i + 1, DIVIDER, path)
            replace, i = _read_section(lines, i, REPLACE, path)
            edits.append(Edit(path, "\n".join(search), "\n".join(replace)))
            path = None  # each block needs its own path line
            continue
        # The last non-fence line before a block is its file path.
        if stripped and not stripped.startswith("```"):
            path = stripped.strip("`*# ").strip()
        i += 1
    return edits


def _read_section(lines: list[str], i: int, end: str, path: str) -> tuple[list[str], int]:
    out = []
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped == end:
            return out, i + 1
        if stripped == SEARCH or (end == DIVIDER and stripped == REPLACE):
            break
        out.append(lines[i])
        i += 1
    raise ApplyError(f"malformed edit block for {path}: expected '{end}'")


def _eol(line: str) -> str:
    return "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""


def _indent(lines: list[str]) -> str:
    for line in lines:
        if line.strip():
            return line[: len(line) - len(line.lstrip())]
    return ""


def _find(bodies: list[str], target: list[str], key, path: str) -> int | None:
    n = len(target)
    want = [key(t) for t in target]
    matches = [i for i in range(len(bodies) - n + 1) if [key(b) for b in bodies[i:i + n]] == want]
    if len(matches) > 1:
        raise ApplyError(f"{path}: SEARCH matches {len(matches)} places, add more context")
    return matches[0] if matches else None


def apply_to_text(content: str, search: str, replace: str, path: str = "") -> str:
    """Replaces whole lines. Untouched lines keep their own line endings."""
    lines = LINE_RE.findall(content)
    default_eol = "\r\n" if "\r\n" in content else "\n"
    r_lines = replace.replace("\r", "").split("\n") if replace else []

    if not search.strip():
        prefix = content if not content or content.endswith("\n") else content + default_eol
        return prefix + "".join(line + default_eol for line in r_lines)

    s_lines = search.replace("\r", "").split("\n")
    bodies = [line.rstrip("\r\n") for line in lines]
    start = _find(bodies, s_lines, lambda s: s, path)
    if start is None:
        # Whitespace-tolerant fallback, then shift the replacement to the file's indentation.
        start = _find(bodies, s_lines, str.strip, path)
        if start is None:
            raise ApplyError(f"{path}: SEARCH block not found in file")
        actual, expected = _indent(bodies[start:start + len(s_lines)]), _indent(s_lines)
        if actual != expected:
            r_lines = [actual + r[len(expected):] if r.strip() and r.startswith(expected) else r
                       for r in r_lines]

    end = start + len(s_lines)
    span = lines[start:end]
    span_eol = _eol(span[0]) or default_eol
    # Reuse each matched line's ending so unchanged lines stay identical.
    new = [r + ((_eol(span[i]) or span_eol) if i < len(span) else span_eol) for i, r in enumerate(r_lines)]
    if new:
        new[-1] = r_lines[-1] + _eol(span[-1])  # keep "no newline at EOF" state
    return "".join(lines[:start]) + "".join(new) + "".join(lines[end:])


def resolve_path(root: Path, rel: str) -> Path:
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ApplyError(f"path escapes the repository: {rel}")
    if is_secret(path):
        raise ApplyError(f"refusing to touch secret file: {rel}")
    return path


def _read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def plan_changes(root, edits: list[Edit], base_hashes: dict[str, str] | None = None) -> Changes:
    """Computes new file contents in memory. Nothing is written."""
    root = Path(root).resolve()
    changes: Changes = {}
    for edit in edits:
        path = resolve_path(root, edit.path)
        rel = path.relative_to(root).as_posix()
        if rel in changes:
            original, current = changes[rel]
        elif path.is_file():
            # Context the model saw must still match the file.
            if base_hashes and rel in base_hashes and sha256(path.read_bytes()) != base_hashes[rel]:
                raise StaleFileError(f"{rel} changed after it was read; re-run with fresh context")
            original = current = _read(path)
        elif path.exists():
            raise ApplyError(f"{rel} is not a regular file")
        elif not edit.search.strip():
            original, current = None, ""
        else:
            raise ApplyError(f"{rel} does not exist")
        changes[rel] = (original, apply_to_text(current, edit.search, edit.replace, rel))
    _check_path_conflicts(root, changes)
    return changes


def _check_path_conflicts(root: Path, changes: Changes) -> None:
    # normcase: on Windows "Pkg" and "pkg" are the same path.
    keys = [os.path.normcase(rel) for rel in changes]
    if len(set(keys)) != len(keys):
        raise ApplyError("changeset targets the same file under different letter cases")
    targets = set(keys)
    for rel in changes:
        parts = rel.split("/")
        for i in range(1, len(parts)):
            ancestor = "/".join(parts[:i])
            if os.path.normcase(ancestor) in targets or (root / ancestor).is_file():
                raise ApplyError(f"{rel} needs {ancestor} to be a directory, but it is a file")


def write_changes(root, changes: Changes, verify: bool = True) -> None:
    """Writes a changeset. With verify, refuses if any target changed since planning."""
    root = Path(root).resolve()
    # Check everything first so we never write a partial changeset.
    if verify:
        try:
            _check_path_conflicts(root, changes)
        except ApplyError as e:
            raise StaleFileError(f"repository changed during review: {e}") from e
    for rel, (original, _) in changes.items():
        path = resolve_path(root, rel)
        if not verify:
            continue
        if original is None and path.exists():
            raise StaleFileError(f"{rel} was created by someone else meanwhile")
        if original is not None and (not path.is_file() or _read(path) != original):
            raise StaleFileError(f"{rel} changed or was deleted during review")
    for rel, (_, new) in changes.items():
        path = resolve_path(root, rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new)


def render_diff(changes: Changes) -> str:
    out = []
    for rel, (original, new) in changes.items():
        for line in difflib.unified_diff(
            (original or "").replace("\r\n", "\n").splitlines(keepends=True),
            new.replace("\r\n", "\n").splitlines(keepends=True),
            fromfile="/dev/null" if original is None else f"a/{rel}",
            tofile=f"b/{rel}",
        ):
            out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(out)
