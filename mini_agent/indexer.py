"""Walks a repo, splits files into chunks and re-indexes only files whose hash changed."""

import ast
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", ".mypy_cache", ".pytest_cache", ".idea", ".vscode",
}
TEXT_EXTS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".rb", ".php", ".kt", ".swift", ".md", ".txt",
    ".json", ".toml", ".yaml", ".yml", ".cfg", ".ini", ".sql", ".html", ".css",
}
SECRET_NAMES = {".env", "id_rsa", "id_ed25519", ".npmrc", ".pypirc"}
SECRET_EXTS = {".pem", ".key", ".pfx", ".p12"}
MAX_FILE_BYTES = 200_000
WINDOW_LINES = 40


@dataclass(frozen=True)
class Chunk:
    path: str
    name: str
    start: int  # 1-based, inclusive
    end: int
    text: str


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_secret(path: Path) -> bool:
    name = path.name.lower()
    return name in SECRET_NAMES or name.startswith(".env.") or path.suffix.lower() in SECRET_EXTS


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def iter_source_files(root: Path):
    # Symlinks are skipped so a harmless-looking name can't pull in outside or secret files.
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")
                             and not _is_link(Path(dirpath) / d))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix.lower() not in TEXT_EXTS or is_secret(path) or _is_link(path):
                continue
            if path.stat().st_size <= MAX_FILE_BYTES:
                yield path


def chunk_text(rel: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    if not lines:
        return []
    if rel.endswith(".py"):
        chunks = _python_chunks(rel, text, lines)
        if chunks:
            return chunks
    return _window_chunks(rel, lines)


def _python_chunks(rel: str, text: str, lines: list[str]) -> list[Chunk]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    chunks, covered = [], set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            end = node.end_lineno or node.lineno
            chunks.append(Chunk(rel, node.name, start, end, "\n".join(lines[start - 1:end])))
            covered.update(range(start, end + 1))
    # Imports, constants and other top-level code become one "<module>" chunk.
    rest = [i for i in range(1, len(lines) + 1) if i not in covered and lines[i - 1].strip()]
    if rest:
        text_rest = "\n".join(lines[i - 1] for i in rest)
        chunks.insert(0, Chunk(rel, "<module>", rest[0], rest[-1], text_rest))
    return chunks


def _window_chunks(rel: str, lines: list[str]) -> list[Chunk]:
    chunks = []
    for start in range(0, len(lines), WINDOW_LINES):
        end = min(start + WINDOW_LINES, len(lines))
        chunks.append(Chunk(rel, f"lines {start + 1}-{end}", start + 1, end, "\n".join(lines[start:end])))
    return chunks


class Index:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self._files: dict[str, tuple[str, list[Chunk]]] = {}

    def refresh(self) -> dict:
        seen, changed = set(), 0
        for path in iter_source_files(self.root):
            rel = path.relative_to(self.root).as_posix()
            seen.add(rel)
            raw = path.read_bytes()
            digest = sha256(raw)
            cached = self._files.get(rel)
            if cached and cached[0] == digest:
                continue
            self._files[rel] = (digest, chunk_text(rel, raw.decode("utf-8", errors="replace")))
            changed += 1
        removed = [rel for rel in self._files if rel not in seen]
        for rel in removed:
            del self._files[rel]
        return {"files": len(self._files), "changed": changed, "removed": len(removed)}

    @property
    def chunks(self) -> list[Chunk]:
        return [c for _, chunks in self._files.values() for c in chunks]

    def hashes(self) -> dict[str, str]:
        return {rel: digest for rel, (digest, _) in self._files.items()}

    def paths(self) -> list[str]:
        return sorted(self._files)
