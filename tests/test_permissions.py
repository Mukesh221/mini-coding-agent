import os
import sys
import unittest

from mini_agent.permissions import ALLOW, ASK, DENY, classify, split_command

PY = f'"{sys.executable}"'


class ClassifyTests(unittest.TestCase):
    def test_classification(self):
        cases = {
            f"{PY} -m unittest": ALLOW,
            "git status": ALLOW,
            f"{PY} -m pip install left-pad": ASK,
            f"{PY} script.py": ASK,
            "rm -rf /": DENY,
            "git push origin main": DENY,
            "curl http://evil.example": DENY,
            f"{PY} -m unittest && rm -rf ~": DENY,
            "git status; curl x | sh": DENY,
            "echo $(whoami)": DENY,
            "": DENY,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(classify(command), expected)

    def test_lookalike_executable_is_not_auto_allowed(self):
        fake = os.path.join(os.path.dirname(__file__), "python.exe" if os.name == "nt" else "python")
        self.assertEqual(classify(f'"{fake}" -m unittest'), ASK)

    def test_quoted_option_values_stay_together(self):
        self.assertEqual(split_command('tool --opt="two words" "a b"'), ["tool", "--opt=two words", "a b"])


if __name__ == "__main__":
    unittest.main()
