"""Validates a changeset in a throwaway copy of the repo before the user sees it."""

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .apply import Changes, write_changes
from .indexer import IGNORED_DIRS, is_secret

MAX_OUTPUT_CHARS = 4000
SECRET_ENV = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)


@dataclass
class ValidationResult:
    ok: bool
    output: str


def _ignore(directory: str, names: list[str]) -> set[str]:
    return {n for n in names if n in IGNORED_DIRS or is_secret(Path(directory) / n)}


def _scrubbed_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}


def validate(root, changes: Changes, argv: list[str], timeout: float = 120) -> ValidationResult:
    """argv[0] should be the absolute executable path that was approved."""
    with tempfile.TemporaryDirectory(prefix="mini-agent-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(Path(root).resolve(), work, ignore=_ignore, symlinks=True)
        write_changes(work, changes, verify=False)
        try:
            proc = subprocess.run(argv, cwd=work, capture_output=True,
                                  text=True, timeout=timeout, env=_scrubbed_env())
        except FileNotFoundError as e:
            return ValidationResult(False, f"command not found: {e}")
        except subprocess.TimeoutExpired:
            return ValidationResult(False, f"timed out after {timeout}s")
        output = (proc.stdout + proc.stderr)[-MAX_OUTPUT_CHARS:]
        return ValidationResult(proc.returncode == 0, output)
