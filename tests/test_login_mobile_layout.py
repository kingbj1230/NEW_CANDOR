import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class LoginMobileLayoutTests(unittest.TestCase):
    """Login / sign-up mobile layout.

    The old login.css had no media query: at 360px the sliding
    two-panel layout squeezed the form into half the screen with
    50px side padding. Mobile now stacks the panels, uses the
    redesign tokens, and keeps touch targets >= 44px.
    """

    @classmethod
    def setUpClass(cls):
        cls.css = _read(os.path.join("static", "css", "login.css"))
        cls.template = _read(os.path.join("templates", "login.html"))

    def test_mobile_breakpoint_stacks_panels_full_width(self):
        self.assertIn("@media (max-width: 767.98px)", self.css)
        mobile = self.css.split("@media (max-width: 767.98px)")[1]
        self.assertIn("flex-direction: column", mobile)
        self.assertIn(".login-form .form-container", mobile)
        self.assertIn("position: relative", mobile)
        self.assertIn("width: 100%", mobile)
        # Inactive form is hidden instead of squeezed beside the overlay.
        self.assertIn(".login-form .sign-up-container", mobile)
        self.assertIn("display: none", mobile)
        self.assertIn(
            ".login-form .container.right-panel-active .sign-up-container",
            mobile,
        )
        # Overlay becomes a switch block under the form.
        self.assertIn(".login-form .overlay-container", mobile)
        self.assertIn("left: 0", mobile)

    def test_no_fixed_viewport_height_or_negative_margin(self):
        self.assertNotIn("height: 100vh", self.css)
        self.assertNotIn("margin: -20px", self.css)
        self.assertIn("100dvh", self.css)
        self.assertIn("env(safe-area-inset-bottom", self.css)

    def test_touch_targets_and_input_zoom_guard(self):
        self.assertIn("min-height: 48px", self.css)
        self.assertIn("font-size: 16px", self.css)
        self.assertIn("min-width: 48px", self.css)  # password toggle
        self.assertIn("width: 20px", self.css)  # remember checkbox

    def test_redesign_tokens_not_legacy_gradient(self):
        self.assertIn("var(--candora-paper", self.css)
        self.assertIn("var(--candora-font-serif", self.css)
        self.assertIn("var(--candora-accent", self.css)
        self.assertNotIn("#FF4B2B", self.css)
        self.assertNotIn("#FF416C", self.css)
        self.assertNotIn("Montserrat", self.css)
        self.assertNotIn("border-radius: 20px", self.css)

    def test_focus_visible_not_removed(self):
        self.assertIn(":focus-visible", self.css)
        self.assertNotIn("outline: none", self.css)

    def test_template_versions_login_css_and_keeps_auth_hooks(self):
        self.assertIn("filename='css/login.css', v='20261221r1'", self.template)
        for hook in (
            'id="signupForm"',
            'id="loginForm"',
            'data-google-auth="signup"',
            'data-google-auth="signin"',
            "data-forgot-password",
            'id="signUp"',
            'id="signIn"',
        ):
            self.assertIn(hook, self.template)


if __name__ == "__main__":
    unittest.main()
