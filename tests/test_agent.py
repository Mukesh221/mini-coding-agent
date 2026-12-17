import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from mini_agent.agent import Agent
from mini_agent.llm import MockLLM

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
TEST_CMD = f'"{sys.executable}" -m unittest'


class AgentEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "calculator"
        shutil.copytree(EXAMPLES / "calculator", self.repo)
        self.llm = MockLLM.from_file(str(EXAMPLES / "mock_responses.txt"))
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def _agent(self, approve: bool) -> Agent:
        return Agent(self.repo, self.llm, test_command=TEST_CMD,
                     confirm=lambda _q: approve, log=self.logs.append)

    def test_retries_after_failed_validation_then_applies(self):
        result = self._agent(approve=True).run("divide is broken and should reject zero")
        self.assertTrue(result.applied, result.message)
        self.assertEqual(result.attempts, 2)
        self.assertIn("raise ValueError", (self.repo / "calc.py").read_text(encoding="utf-8"))
        # The second request carried the test failure back to the model.
        self.assertIn("Validation failed", self.llm.calls[1][-1]["content"])
        # Retrieval surfaced the right function in the first prompt.
        self.assertIn("def divide(a, b)", self.llm.calls[0][1]["content"])

    def test_rejected_changes_are_not_written(self):
        before = (self.repo / "calc.py").read_text(encoding="utf-8")
        result = self._agent(approve=False).run("divide is broken")
        self.assertFalse(result.applied)
        self.assertEqual((self.repo / "calc.py").read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
