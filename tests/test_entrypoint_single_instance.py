import json
import os
import subprocess
import sys
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_CHILD_PRELUDE = """
import importlib.util, io, json, os, sys
repo = os.environ["REPO_ROOT"]
os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
sys.path.insert(0, repo)
os.chdir(repo)
"""

_CHILD_LOADERS = {
    "alt_module_name": """
spec = importlib.util.spec_from_file_location("vercel_flask_entry", os.path.join(repo, "app.py"))
mod = importlib.util.module_from_spec(spec)
sys.modules["vercel_flask_entry"] = mod
spec.loader.exec_module(mod)
flask_app = mod.app
""",
    "normal_import": """
import app as mod
flask_app = mod.app
""",
    "api_index": """
import api.index as mod
flask_app = mod.app
""",
}

_CHILD_MAIN = """
flask_app = mod.app
rules = sorted(str(rule) for rule in flask_app.url_map.iter_rules())
client = flask_app.test_client()
login_status = client.get("/login").status_code
mod._supabase_request = lambda *args, **kwargs: []
politicians_resp = client.get("/api/politicians")
print(json.dumps({
    "rules": rules,
    "login_status": login_status,
    "politicians_status": politicians_resp.status_code,
    "politicians_body": politicians_resp.get_data(as_text=True)[:80],
}))
"""


def _run_loader(mode):
    script = _CHILD_PRELUDE + _CHILD_LOADERS[mode] + _CHILD_MAIN
    env = dict(os.environ)
    env["REPO_ROOT"] = REPO_ROOT
    env["PYTHONPATH"] = REPO_ROOT
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise AssertionError(f"loader {mode} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


class EntrypointSingleInstanceTests(unittest.TestCase):
    def test_alternate_module_name_binds_all_routes_to_served_app(self):
        result = _run_loader("alt_module_name")
        self.assertGreater(len(result["rules"]), 40)
        self.assertIn("/login", result["rules"])
        self.assertIn("/api/politicians", result["rules"])
        self.assertEqual(result["login_status"], 200)
        self.assertEqual(result["politicians_status"], 200)
        self.assertIn("politicians", result["politicians_body"])

    def test_all_loaders_produce_the_same_route_table(self):
        alt = _run_loader("alt_module_name")
        normal = _run_loader("normal_import")
        api = _run_loader("api_index")
        self.assertEqual(alt["rules"], normal["rules"])
        self.assertEqual(alt["rules"], api["rules"])


if __name__ == "__main__":
    unittest.main()
