"""Behavioral regression for the evaluated-cohort labels on the home page."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HomeCountsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for frontend execution")
    def test_metrics_ranking_and_public_assembly_counts(self):
        subprocess.run(["node", str(ROOT / "tests/home_counts.test.cjs")], cwd=ROOT, check=True)
