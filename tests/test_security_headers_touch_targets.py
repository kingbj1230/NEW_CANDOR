import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class SecurityHeadersTouchTargetTests(unittest.TestCase):
    def test_permissions_policy_blocks_unused_device_features(self):
        app_py = (ROOT / "app.py").read_text(encoding="utf-8-sig")
        for feature in ("payment=()", "usb=()", "bluetooth=()", "browsing-topics=()"):
            self.assertIn(feature, app_py)

    def test_csp_restricts_manifest_and_workers(self):
        svc = (ROOT / "services" / "http_security_service.py").read_text(encoding="utf-8-sig")
        self.assertIn("manifest-src 'self'", svc)
        self.assertIn("worker-src 'self' blob:", svc)

    def test_login_touch_targets_at_least_44px(self):
        css = (ROOT / "static" / "css" / "login.css").read_text(encoding="utf-8-sig")
        self.assertIn("min-height: 44px", css)
        self.assertIn("a[data-forgot-password]", css)

    def test_login_css_version_bumped(self):
        html = (ROOT / "templates" / "login.html").read_text(encoding="utf-8-sig")
        self.assertIn("20261221r2", html)


if __name__ == "__main__":
    unittest.main()
