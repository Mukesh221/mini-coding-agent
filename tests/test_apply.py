import os
import tempfile
import unittest
from pathlib import Path

from mini_agent.apply import (ApplyError, Edit, StaleFileError, apply_to_text, parse_edits,
                              plan_changes, render_diff, write_changes)
from mini_agent.indexer import sha256


class ParseEditsTests(unittest.TestCase):
    def test_parses_multiple_blocks_and_paths(self):
        reply = """Some explanation.

`a.py`
<<<<<<< SEARCH
x = 1
=======
x = 2
>>>>>>> REPLACE

b.py
<<<<<<< SEARCH
=======
print("new")
>>>>>>> REPLACE
"""
        self.assertEqual(parse_edits(reply), [Edit("a.py", "x = 1", "x = 2"),
                                             Edit("b.py", "", 'print("new")')])

    def test_unterminated_block_raises(self):
        with self.assertRaises(ApplyError):
            parse_edits("a.py\n<<<<<<< SEARCH\nx\n=======\ny\n")

    def test_block_without_its_own_path_raises(self):
        reply = ("a.py\n<<<<<<< SEARCH\nx\n=======\ny\n>>>>>>> REPLACE\n"
                 "<<<<<<< SEARCH\nz\n=======\nw\n>>>>>>> REPLACE\n")
        with self.assertRaises(ApplyError):
            parse_edits(reply)

    def test_missing_divider_raises(self):
        reply = ("a.py\n<<<<<<< SEARCH\nx\n>>>>>>> REPLACE\n"
                 "b.py\n<<<<<<< SEARCH\nz\n=======\nw\n>>>>>>> REPLACE\n")
        with self.assertRaises(ApplyError):
            parse_edits(reply)


class ApplyToTextTests(unittest.TestCase):
    def test_ambiguous_match_raises(self):
        with self.assertRaises(ApplyError):
            apply_to_text("x = 1\nx = 1\n", "x = 1", "x = 2")

    def test_missing_search_raises(self):
        with self.assertRaises(ApplyError):
            apply_to_text("x = 1\n", "y = 1", "y = 2")

    def test_fuzzy_match_reindents_replacement(self):
        content = "class A:\n    def f(self):\n        return 1\n"
        new = apply_to_text(content, "def f(self):\n    return 1", "def f(self):\n    return 2")
        self.assertEqual(new, "class A:\n    def f(self):\n        return 2\n")

    def test_preserves_crlf(self):
        self.assertEqual(apply_to_text("a = 1\r\nb = 2\r\n", "b = 2", "b = 3"), "a = 1\r\nb = 3\r\n")

    def test_mixed_line_endings_only_touch_edited_lines(self):
        self.assertEqual(apply_to_text("a\r\nb\nc\n", "a", "A"), "A\r\nb\nc\n")

    def test_matches_whole_lines_not_substrings(self):
        self.assertEqual(apply_to_text("x = 10\nx = 1\n", "x = 1", "x = 2"), "x = 10\nx = 2\n")

    def test_unindented_search_reindents_multiline_replacement(self):
        content = "def f():\n    return 1\n"
        new = apply_to_text(content, "return 1", "log()\nreturn 2")
        self.assertEqual(new, "def f():\n    log()\n    return 2\n")

    def test_keeps_missing_newline_at_eof(self):
        self.assertEqual(apply_to_text("a\nb", "b", "c"), "a\nc")

    def test_deleting_lines_leaves_no_blank_line(self):
        self.assertEqual(apply_to_text("a\nb\nc\n", "b", ""), "a\nc\n")

    def test_multiline_edit_keeps_each_lines_own_ending(self):
        self.assertEqual(apply_to_text("one\r\ntwo\nthree\r\n", "one\ntwo\nthree", "ONE\ntwo\nthree"),
                         "ONE\r\ntwo\nthree\r\n")

    def test_blank_lines_in_search_are_required(self):
        with self.assertRaises(ApplyError):
            apply_to_text("x\n", "\nx", "y")

    def test_diff_shows_removal_and_addition_without_trailing_newline(self):
        diff = render_diff({"f.txt": ("old", "new")})
        self.assertIn("-old\n\\ No newline at end of file\n+new\n", diff)


class PlanAndWriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "a.py").write_text("x = 1\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_rejects_path_outside_repo(self):
        with self.assertRaises(ApplyError):
            plan_changes(self.root, [Edit("../evil.py", "", "boom")])

    def test_rejects_secret_files(self):
        with self.assertRaises(ApplyError):
            plan_changes(self.root, [Edit(".env", "", "KEY=1")])

    def test_creates_new_file(self):
        changes = plan_changes(self.root, [Edit("pkg/new.py", "", "y = 2")])
        write_changes(self.root, changes)
        self.assertEqual((self.root / "pkg" / "new.py").read_text(encoding="utf-8"), "y = 2\n")

    def test_detects_file_changed_by_user_before_write(self):
        hashes = {"a.py": sha256((self.root / "a.py").read_bytes())}
        changes = plan_changes(self.root, [Edit("a.py", "x = 1", "x = 2")], hashes)
        (self.root / "a.py").write_text("x = 99\n", encoding="utf-8")
        with self.assertRaises(StaleFileError):
            write_changes(self.root, changes)
        self.assertEqual((self.root / "a.py").read_text(encoding="utf-8"), "x = 99\n")

    def test_detects_unindexed_file_changed_or_deleted_before_write(self):
        changes = plan_changes(self.root, [Edit("a.py", "x = 1", "x = 2")])
        (self.root / "a.py").unlink()
        with self.assertRaises(StaleFileError):
            write_changes(self.root, changes)
        self.assertFalse((self.root / "a.py").exists())

    def test_rejects_file_and_directory_conflict_before_writing(self):
        edits = [Edit("pkg", "", "x"), Edit("pkg/new.py", "", "y")]
        with self.assertRaises(ApplyError):
            plan_changes(self.root, edits)
        self.assertFalse((self.root / "pkg").exists())

    @unittest.skipUnless(os.name == "nt", "case-insensitive paths are a Windows concern")
    def test_rejects_case_variant_conflict_on_windows(self):
        with self.assertRaises(ApplyError):
            plan_changes(self.root, [Edit("Pkg", "", "x"), Edit("pkg/new.py", "", "y")])

    def test_parent_turned_into_file_during_review_writes_nothing(self):
        changes = plan_changes(self.root, [Edit("a.py", "x = 1", "x = 2"), Edit("pkg/new.py", "", "y")])
        (self.root / "pkg").write_text("now a file", encoding="utf-8")
        with self.assertRaises(StaleFileError):
            write_changes(self.root, changes)
        self.assertEqual((self.root / "a.py").read_text(encoding="utf-8"), "x = 1\n")


if __name__ == "__main__":
    unittest.main()
