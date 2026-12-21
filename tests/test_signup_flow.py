import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8-sig") as fh:
        return fh.read()


class SignupFlowTests(unittest.TestCase):
    """Regression tests for the sign-up flow fixes.

    - Supabase answers signUp for an address that is already registered
      with an obfuscated user whose `identities` array is empty and sends
      no email. Treat that as an already-registered email instead of
      telling the user a confirmation mail was sent.
    - Spell out what the confirmation mail looks like (and to check spam).
    - When email confirmation is off and signUp returns a session, sync the
      Flask session and finish the login.
    - `/login` -> navbar `회원가입` changes only the #signup hash; switch to
      the sign-up panel on hashchange as well.
    - Map Supabase's `email_address_not_authorized` error.
    - Bump userAuth.js / login-ui.js cache versions.
    """

    @classmethod
    def setUpClass(cls):
        cls.user_auth = _read(os.path.join("static", "js", "userAuth.js"))
        cls.login_ui = _read(os.path.join("static", "js", "login-ui.js"))
        cls.layout = _read(os.path.join("templates", "layout.html"))
        cls.login = _read(os.path.join("templates", "login.html"))

    def test_existing_email_obfuscated_user_is_detected(self):
        self.assertIn("Array.isArray(data.user.identities) && data.user.identities.length === 0", self.user_auth)
        self.assertIn("alert(AUTH_SIGNUP_ALREADY_REGISTERED_MESSAGE);", self.user_auth)

    def test_confirmation_sent_message_is_specific(self):
        self.assertIn("가입 확인 메일을 보냈습니다", self.user_auth)
        self.assertIn("스팸함", self.user_auth)
        self.assertNotIn("gmail 확인이 필요합니다", self.user_auth)

    def test_signup_with_session_syncs_flask_and_redirects(self):
        self.assertIn("if (data?.session?.access_token) {", self.user_auth)
        self.assertIn("await syncFlaskLogin(data.session.access_token, data.user || null);", self.user_auth)
        self.assertIn("window.location.href = OAUTH_POST_LOGIN_REDIRECT_PATH;", self.user_auth)

    def test_email_address_not_authorized_error_is_mapped(self):
        self.assertIn('code === "email_address_not_authorized"', self.user_auth)
        self.assertIn("AUTH_SIGNUP_EMAIL_NOT_AUTHORIZED_MESSAGE", self.user_auth)

    def test_signup_hash_change_opens_signup_panel(self):
        self.assertIn('window.addEventListener("hashchange", openSignUpPanelFromHash);', self.user_auth)
        self.assertIn('if (window.location.hash === "#signup") {', self.user_auth)
        self.assertIn('syncHash("#signup");', self.login_ui)
        self.assertIn('syncHash("");', self.login_ui)

    def test_signup_script_versions_bumped(self):
        self.assertIn("js/userAuth.js', v='20260329r5'", self.layout)
        self.assertIn("js/login-ui.js', v='20260326r2'", self.login)

    def test_forms_still_post_to_login(self):
        self.assertIn('<form id="signupForm" method="post" action="/login"', self.login)
        self.assertIn('<form id="loginForm" method="post" action="/login"', self.login)


if __name__ == "__main__":
    unittest.main()
