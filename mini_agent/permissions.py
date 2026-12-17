"""Classifies shell commands as allow / ask / deny before anything runs."""

import os
import re
import shlex
import shutil
import sys

ALLOW, ASK, DENY = "allow", "ask", "deny"

# Chaining, pipes, redirects and substitution can hide a second command.
SHELL_META = re.compile(r"[;&|`<>\n]|\$\(")

SAFE_PREFIXES = {
    ("python", "-m", "unittest"), ("python", "-m", "pytest"), ("pytest",),
    ("npm", "test"), ("go", "test"), ("cargo", "test"), ("dotnet", "test"),
    ("git", "status"), ("git", "diff"), ("git", "log"),
}
DENIED_PROGRAMS = {
    "sudo", "su", "rm", "del", "rmdir", "rd", "format", "mkfs", "dd", "shutdown",
    "reboot", "curl", "wget", "ssh", "scp", "nc", "ncat", "bash", "sh", "zsh",
    "cmd", "powershell", "pwsh", "remove-item", "invoke-webrequest",
}
DENIED_PREFIXES = {("git", "push"), ("git", "reset"), ("git", "clean"), ("npm", "publish")}
PROGRAM_ALIASES = {"python3": "python", "py": "python"}


def _windows_split(command: str) -> list[str]:
    # Same rules Windows programs use to read their own arguments.
    import ctypes
    from ctypes import wintypes

    if not command.strip():
        return []
    to_argv = ctypes.windll.shell32.CommandLineToArgvW
    to_argv.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    to_argv.restype = ctypes.POINTER(wintypes.LPWSTR)
    argc = ctypes.c_int()
    argv = to_argv(command, ctypes.byref(argc))
    if not argv:
        raise ValueError(f"cannot parse command: {command!r}")
    try:
        return [argv[i] for i in range(argc.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def split_command(command: str) -> list[str]:
    return _windows_split(command) if os.name == "nt" else shlex.split(command)


def resolve_executable(token: str) -> str | None:
    found = shutil.which(token)
    return os.path.normcase(os.path.realpath(found)) if found else None


def _program(token: str) -> str:
    name = os.path.basename(token).lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return PROGRAM_ALIASES.get(name, name)


def _is_trusted(token: str, program: str) -> bool:
    """True when the executable is the one PATH (or this Python) would run anyway."""
    actual = resolve_executable(token)
    if actual is None:
        return False
    trusted = {resolve_executable(program), resolve_executable(os.path.basename(token))}
    if program == "python":
        trusted.add(resolve_executable(sys.executable))
    return actual in trusted


def _starts_with(args: list[str], prefixes) -> bool:
    return any(tuple(args[:len(p)]) == p for p in prefixes)


def classify(command: str) -> str:
    if SHELL_META.search(command):
        return DENY
    try:
        argv = split_command(command)
    except ValueError:
        return DENY
    if not argv:
        return DENY
    args = [_program(argv[0])] + argv[1:]
    if args[0] in DENIED_PROGRAMS or _starts_with(args, DENIED_PREFIXES):
        return DENY
    if _starts_with(args, SAFE_PREFIXES) and _is_trusted(argv[0], args[0]):
        return ALLOW
    return ASK
