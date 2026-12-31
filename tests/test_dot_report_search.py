"""Behavioral regression for content reports and the deferred search input."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReportSearchTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for frontend execution")
    def test_report_and_search_behaviors(self):
        subprocess.run(["node", str(ROOT / "tests/dot_report_search.test.cjs")], cwd=ROOT, check=True)
