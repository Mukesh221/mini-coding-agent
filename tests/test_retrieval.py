import tempfile
import unittest
from pathlib import Path

from mini_agent.context import build_context
from mini_agent.indexer import Index, chunk_text
from mini_agent.retrieval import Retriever, tokenize


class IndexTests(unittest.TestCase):
    def test_python_files_are_chunked_by_definition(self):
        chunks = chunk_text("m.py", "import os\n\ndef a():\n    pass\n\nclass B:\n    x = 1\n")
        self.assertEqual([c.name for c in chunks], ["<module>", "a", "B"])
        self.assertEqual((chunks[1].start, chunks[1].end), (3, 4))

    def test_refresh_is_incremental_and_skips_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("def a():\n    pass\n", encoding="utf-8")
            (root / "b.py").write_text("def b():\n    pass\n", encoding="utf-8")
            (root / "c.py").write_text("def c():\n    pass\n", encoding="utf-8")
            (root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "dep.js").write_text("x", encoding="utf-8")
            index = Index(root)
            self.assertEqual(index.refresh(), {"files": 3, "changed": 3, "removed": 0})

            # c.py is untouched, so only a.py should be re-chunked.
            (root / "a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
            (root / "b.py").unlink()
            self.assertEqual(index.refresh(), {"files": 2, "changed": 1, "removed": 1})

    def test_symlinked_files_are_not_indexed(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            secret = Path(outside) / "sentinel.txt"
            secret.write_text("outside", encoding="utf-8")
            try:
                (Path(tmp) / "notes.txt").symlink_to(secret)
            except OSError:
                self.skipTest("symlinks not permitted here")
            index = Index(tmp)
            index.refresh()
            self.assertEqual(index.paths(), [])


class RetrievalTests(unittest.TestCase):
    def test_tokenize_splits_identifiers(self):
        self.assertEqual(tokenize("getUserName"), ["get", "user", "name", "getusername"])
        self.assertIn("parse", tokenize("parse_http_header"))

    def test_relevant_chunk_ranks_first(self):
        chunks = chunk_text("svc.py", (
            "def send_email(to, body):\n    smtp.send(to, body)\n\n"
            "def verify_token(token):\n    return jwt.decode(token)\n\n"
            "def resize_image(img):\n    return img.thumbnail()\n"))
        hits = Retriever(chunks).search("the auth token verification is broken")
        self.assertEqual(hits[0][1].name, "verify_token")


class ContextTests(unittest.TestCase):
    def test_budget_keeps_best_chunks_and_pinned_files(self):
        chunks = chunk_text("m.py", "def a():\n    " + "x = 1\n    " * 200 + "\ndef b():\n    pass\n")
        hits = [(2.0, chunks[1]), (1.0, chunks[0])]  # b, a
        ctx = build_context("task", hits, ["m.py"], {"p.py": "pinned"}, budget_tokens=100)
        self.assertIn("p.py (full file)", ctx)
        self.assertIn("def b()", ctx)
        self.assertNotIn("def a()", ctx)

    def test_oversized_pinned_file_still_gets_its_chunks(self):
        chunks = chunk_text("m.py", "def a():\n    pass\n")
        ctx = build_context("task", [(1.0, chunks[0])], ["m.py"], {"m.py": "x" * 10_000}, budget_tokens=100)
        self.assertNotIn("full file", ctx)
        self.assertIn("def a()", ctx)


if __name__ == "__main__":
    unittest.main()
