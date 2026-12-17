import argparse
import os

from .agent import Agent
from .indexer import Index
from .llm import LLMError, make_llm
from .retrieval import Retriever


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mini_agent", description="Toy AI coding assistant.")
    parser.add_argument("task", help="what you want changed, in plain English")
    parser.add_argument("--repo", default=".", help="repository root (default: current dir)")
    parser.add_argument("--test", help="validation command, e.g. \"python -m unittest\"")
    parser.add_argument("--llm", default=os.environ.get("MINI_AGENT_LLM", "openai"),
                        help="'openai' (OpenAI-compatible) or 'mock:<file>'")
    parser.add_argument("--file", action="append", default=[], help="always include this file (repeatable)")
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--budget", type=int, default=6000, help="context token budget")
    parser.add_argument("--yes", action="store_true", help="auto-approve (for scripts/demos)")
    parser.add_argument("--search-only", action="store_true", help="show retrieved code and exit")
    args = parser.parse_args(argv)

    if args.search_only:
        index = Index(args.repo)
        index.refresh()
        for score, c in Retriever(index.chunks).search(args.task):
            print(f"{score:6.2f}  {c.path}:{c.start}-{c.end}  {c.name}")
        return 0

    agent_kwargs = {"confirm": (lambda _q: True)} if args.yes else {}
    try:
        agent = Agent(args.repo, make_llm(args.llm), test_command=args.test,
                      max_attempts=args.max_attempts, token_budget=args.budget, **agent_kwargs)
        result = agent.run(args.task, args.file)
    except (LLMError, ValueError) as e:
        print(f"error: {e}")
        return 2
    print(result.message)
    return 0 if result.applied else 1
