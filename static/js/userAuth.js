const SUPABASE_URL = "https://txumpkghskgiprwqpigg.supabase.co";
const SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InR4dW1wa2doc2tnaXByd3FwaWdnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3Njc3NzU1MDksImV4cCI6MjA4MzM1MTUwOX0.kpChb4rlwOU_q8_q9DMn_0ZbOizhmwsjl4rjA9ZCQWk";

let supabaseClient = null;
const AUTO_LOGOUT_IDLE_MS = 3 * 60 * 60 * 1000;
const ACTIVITY_SYNC_MIN_INTERVAL_MS = 2 * 60 * 1000;
const OAUTH_LOGIN_PATH = "/login";
const OAUTH_EMAIL_CALLBACK_PATH = "/auth/callback";
const OAUTH_POST_LOGIN_REDIRECT_PATH = "/";
const AUTH_PASSWORD_MIN_LENGTH = 6;
const FORGOT_PASSWORD_SENDING_LABEL = "메일을 보내는 중입니다.";
const FORGOT_PASSWORD_COOLDOWN_MS = 60 * 1000;
const AUTH_PUBLIC_UNKNOWN_ERROR_MESSAGE = "알 수 없는 오류가 발생했습니다! 계속 문제가 발생할 경우 관리자에게 문의해주세요!";
const AUTH_PUBLIC_INVALID_LOGIN_MESSAGE = "gmail 또는 password가 틀렸습니다.";
const AUTH_PUBLIC_EMAIL_CONFIRM_MESSAGE = "이메일 확인이 필요합니다. 가입 확인 메일의 확인 링크를 눌러 주세요. 메일이 보이지 않으면 스팸함도 확인해 주세요.";
const AUTH_SIGNUP_CONFIRM_EMAIL_SENT_MESSAGE = "가입 확인 메일을 보냈습니다. 메일함(스팸함 포함)에서 확인 링크를 눌러 가입을 완료해 주세요.";
const AUTH_SIGNUP_EMAIL_NOT_AUTHORIZED_MESSAGE = "이 이메일로는 가입 확인 메일을 보낼 수 없습니다. 관리자에게 문의해 주세요.";
const AUTH_SIGNUP_ALREADY_REGISTERED_MESSAGE = "이미 가입된 이메일입니다. 로그인하시거나 비밀번호를 재설정해 주세요.";
const AUTH_SIGNUP_EMAIL_SEND_FAILED_MESSAGE = "가입 확인 메일을 보내지 못했습니다. 잠시 후 다시 시도해 주세요. 계속 실패하면 관리자에게 문의해 주세요.";
const AUTH_SIGNUP_EMAIL_RATE_LIMIT_MESSAGE = "이메일 발송 한도를 초과했습니다. 잠시 후 다시 시도해 주세요.";
const AUTH_SIGNUP_WEAK_PASSWORD_MESSAGE = "비밀번호가 너무 약합니다. 6자 이상의 더 안전한 비밀번호를 입력해 주세요.";
const AUTH_SIGNUP_INVALID_EMAIL_MESSAGE = "이메일 형식을 확인해 주세요.";
const AUTH_SIGNUP_DISABLED_MESSAGE = "현재 회원가입이 일시적으로 제한되어 있습니다. 관리자에게 문의해 주세요.";
const AUTH_SIGNUP_RATE_LIMIT_MESSAGE = "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.";
const AUTH_SIGNUP_DATABASE_ERROR_MESSAGE = "회원가입 처리 중 서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.";
const REMEMBER_LOGIN_ENABLED_KEY = "candor:remember_login_enabled";
const REMEMBER_LOGIN_EMAIL_KEY = "candor:remember_login_email";
// Legacy key: older builds stored the password in plaintext localStorage.
// It is only referenced so existing values can be removed from users' browsers.
const REMEMBER_LOGIN_LEGACY_PASSWORD_KEY = "candor:remember_login_password";
let inactivityTimerId = null;
let autoLogoutRunning = false;
let activitySyncInFlight = false;
let lastActivitySyncAt = 0;
let fetchActivityTrackingBound = false;
let forgotPasswordInFlight = false;
let forgotPasswordLastSentAt = 0;

function normalizeOrigin(rawValue) {
  const text = String(rawValue || "").trim();
  if (!text) return "";
  try {
    return new URL(text).origin;
  } catch (_err) {
    return "";
  }
}

function getAuthRedirectOrigin() {
  const preferred = normalizeOrigin(window.APP_CONTEXT?.authRedirectOrigin);
  if (preferred) return preferred;
  return normalizeOrigin(window.location.origin) || window.location.origin;
}

function toErrorText(error) {
  if (!error) return "";
  if (typeof error === "string") return error;
  if (typeof error.message === "string") return error.message;
  try {
    return JSON.stringify(error);
  } catch (_err) {
    return String(error);
  }
}

function containsAny(text, keywords) {
  return keywords.some((keyword) => text.includes(keyword));
}

function isEmailConfirmationError(error) {
  const text = toErrorText(error).toLowerCase();
  return containsAny(text, [
    "email not confirmed",
    "email_not_confirmed",
    "confirm your email",
    "verify your email",
    "email verification",
    "signup requires email verification",
  ]);
}

function isInvalidLoginError(error) {
  const text = toErrorText(error).toLowerCase();
  return containsAny(text, [
    "invalid login credentials",
    "invalid credentials",
    "invalid email or password",
    "email or password",
    "invalid grant",
    "wrong password",
  ]);
}

function toPublicAuthErrorMessage(error, context = "default") {
  if (isEmailConfirmationError(error)) {
    return AUTH_PUBLIC_EMAIL_CONFIRM_MESSAGE;
  }
  if (context === "signin" && isInvalidLoginError(error)) {
    return AUTH_PUBLIC_INVALID_LOGIN_MESSAGE;
  }
  if (context === "signup") {
    return toPublicSignUpErrorMessage(error);
  }
  return AUTH_PUBLIC_UNKNOWN_ERROR_MESSAGE;
}

function getAuthErrorCode(error) {
  if (!error || typeof error !== "object") return "";
  return String(error.code || error.error_code || "").trim().toLowerCase();
}

function toAuthErrorDetailsText(error) {
  const parts = [toErrorText(error)];
  if (error && typeof error === "object") {
    for (const key of ["error_description", "details", "hint", "name"]) {
      const value = error[key];
      if (typeof value === "string" && value.trim()) parts.push(value);
    }
  }
  return parts.join(" ").toLowerCase();
}

function getAuthErrorStatus(error) {
  const status = Number(error?.status);
  return Number.isFinite(status) ? status : 0;
}

function toPublicSignUpErrorMessage(error) {
  const code = getAuthErrorCode(error);
  const text = toAuthErrorDetailsText(error);
  const status = getAuthErrorStatus(error);

  if (
    code === "email_address_not_authorized"
    || containsAny(text, ["email address not authorized", "email_address_not_authorized"])
  ) {
    return AUTH_SIGNUP_EMAIL_NOT_AUTHORIZED_MESSAGE;
  }
  if (
    code === "email_provider_disabled"
    || containsAny(text, ["error sending confirmation email", "error sending magic link email", "failed to send email", "smtp"])
  ) {
    return AUTH_SIGNUP_EMAIL_SEND_FAILED_MESSAGE;
  }
  if (
    code === "over_email_send_rate_limit"
    || containsAny(text, ["email rate limit exceeded", "over_email_send_rate_limit", "you can only request this after"])
  ) {
    return AUTH_SIGNUP_EMAIL_RATE_LIMIT_MESSAGE;
  }
  if (
    code === "user_already_exists"
    || code === "email_exists"
    || containsAny(text, ["user already registered", "already been registered", "already registered", "already exists"])
  ) {
    return AUTH_SIGNUP_ALREADY_REGISTERED_MESSAGE;
  }
  if (
    code === "weak_password"
    || containsAny(text, ["password should be at least", "password is too weak", "weak password", "password must be"])
  ) {
    return AUTH_SIGNUP_WEAK_PASSWORD_MESSAGE;
  }
  if (
    code === "invalid_email"
    || code === "email_address_invalid"
    || containsAny(text, ["unable to validate email address", "invalid email", "email address is invalid", "invalid format"])
  ) {
    return AUTH_SIGNUP_INVALID_EMAIL_MESSAGE;
  }
  if (
    code === "signup_disabled"
    || containsAny(text, ["signups not allowed for this instance", "signup is disabled", "signups not allowed"])
  ) {
    return AUTH_SIGNUP_DISABLED_MESSAGE;
  }
  if (containsAny(text, ["database error saving new user"])) {
    return AUTH_SIGNUP_DATABASE_ERROR_MESSAGE;
  }
  if (
    status === 429
    || code.includes("rate_limit")
    || containsAny(text, ["rate limit", "too many requests"])
  ) {
    return AUTH_SIGNUP_RATE_LIMIT_MESSAGE;
  }
  return AUTH_PUBLIC_UNKNOWN_ERROR_MESSAGE;
}

//supabase 클라이언트를 가져오는 함수
function getSupabaseClient() {
  if (!window.supabase) {
    console.error("Supabase SDK가 로드되지 않았습니다.");
    return null;
  }

  if (!supabaseClient) {
    supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY);
  }

  return supabaseClient;
}

// id 입력값을 공백을 제외하고 가져오도록 하는 함수 
function valueById(id) {
  return document.getElementById(id)?.value?.trim() || "";
}

function getRememberCheckInputs() {
  return [
    document.getElementById("loginRememberLogin"),
    document.getElementById("signupRememberLogin"),
  ].filter(Boolean);
}

function setRememberChecked(checked) {
  getRememberCheckInputs().forEach((input) => {
    input.checked = !!checked;
  });
}

function isRememberChecked() {
  return getRememberCheckInputs().some((input) => input.checked);
}

function loadRememberedLoginInfo() {
  // Never keep passwords in localStorage; purge any value saved by older builds.
  localStorage.removeItem(REMEMBER_LOGIN_LEGACY_PASSWORD_KEY);

  const enabled = localStorage.getItem(REMEMBER_LOGIN_ENABLED_KEY) === "1";
  const rememberedEmail = localStorage.getItem(REMEMBER_LOGIN_EMAIL_KEY) || "";
  setRememberChecked(enabled);
  if (!enabled) return;

  const loginEmailInput = document.getElementById("loginEmail");
  const signupEmailInput = document.getElementById("signupEmail");

  if (rememberedEmail) {
    if (loginEmailInput && !loginEmailInput.value) loginEmailInput.value = rememberedEmail;
    if (signupEmailInput && !signupEmailInput.value) signupEmailInput.value = rememberedEmail;
  }
}

function persistRememberedLoginInfo(email) {
  localStorage.removeItem(REMEMBER_LOGIN_LEGACY_PASSWORD_KEY);

  const shouldRemember = isRememberChecked();
  if (!shouldRemember) {
    localStorage.removeItem(REMEMBER_LOGIN_ENABLED_KEY);
    localStorage.removeItem(REMEMBER_LOGIN_EMAIL_KEY);
    return;
  }

  localStorage.setItem(REMEMBER_LOGIN_ENABLED_KEY, "1");
  if (email) {
    localStorage.setItem(REMEMBER_LOGIN_EMAIL_KEY, email);
  }
}

function bindRememberLoginOption() {
  const rememberInputs = getRememberCheckInputs();
  if (!rememberInputs.length) return;

  rememberInputs.forEach((input) => {
    input.addEventListener("change", () => {
      setRememberChecked(input.checked);
      if (!input.checked) {
        localStorage.removeItem(REMEMBER_LOGIN_ENABLED_KEY);
        localStorage.removeItem(REMEMBER_LOGIN_EMAIL_KEY);
        localStorage.removeItem(REMEMBER_LOGIN_LEGACY_PASSWORD_KEY);
      } else {
        const email = valueById("loginEmail") || valueById("signupEmail");
        persistRememberedLoginInfo(email);
      }
    });
  });
}

async function maybeStoreBrowserCredential(email, password) {
  if (!isRememberChecked()) return;
  if (!("credentials" in navigator) || !window.PasswordCredential) return;
  if (!email || !password) return;

  try {
    const credential = new window.PasswordCredential({
      id: email,
      password,
      name: email,
    });
    await navigator.credentials.store(credential);
  } catch (err) {
    console.warn("브라우저 자격 증명 저장 실패:", err?.message || err);
  }
}

function bindPasswordVisibilityToggles() {
  const buttons = Array.from(document.querySelectorAll("[data-toggle-password]"));
  if (!buttons.length) return;

  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      const targetId = button.getAttribute("data-toggle-password") || "";
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      const isPasswordType = input.type === "password";
      input.type = isPasswordType ? "text" : "password";
      button.textContent = isPasswordType ? "숨기기" : "보기";
      button.setAttribute("aria-pressed", isPasswordType ? "true" : "false");
      button.setAttribute("aria-label", isPasswordType ? "비밀번호 숨기기" : "비밀번호 보기");
    });
  });
}

function getHashParams() {
  const rawHash = String(window.location.hash || "");
  const payload = rawHash.startsWith("#") ? rawHash.slice(1) : rawHash;
  return new URLSearchParams(payload);
}

function isPasswordRecoveryFlow() {
  return getHashParams().get("type") === "recovery";
}

//supabase 로그인상태를 Flask 세션과 동기화하는 함수
async function syncFlaskLogin(accessToken, user = null) {
  if (!accessToken) {
    throw new Error("flask_login_access_token_missing");
  }
  const resp = await fetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      access_token: accessToken,
      user_id: user?.id || null,
      email: user?.email || null,
    }),
  });

  if (!resp.ok) {
    throw new Error("flask_login_sync_failed");
  }
}

//supabase 로그아웃 상태를 Flask 세션과 동기화하는 함수
async function syncFlaskLogout(options = {}) {
  const useKeepAlive = !!options.keepalive;
  const resp = await fetch("/auth/logout", {
    method: "POST",
    keepalive: useKeepAlive,
  });
  if (!resp.ok) {
    throw new Error("flask_logout_sync_failed");
  }
}

// 회원가입 함수
// options.quiet=true → 네이티브 alert 대신 {data, error}만 돌려준다(v3 로그인 모달의 인라인 메시지용).
async function handleSignUp(emailArg, passwordArg, nameArg, options = {}) {
  const quiet = Boolean(options && options.quiet);
  const notify = (message) => { if (!quiet) alert(message); };
  const client = getSupabaseClient();
  if (!client) return { data: null, error: new Error("Supabase client not initialized") };
  const authRedirectOrigin = getAuthRedirectOrigin();

  const email = emailArg || valueById("signupEmail") || valueById("email");
  const password = passwordArg || valueById("signupPassword") || valueById("password");
  const name = nameArg || valueById("signupName");

  if (!email || !password) {
    const error = new Error("이메일과 비밀번호를 입력해 주세요.");
    notify(error.message);
    return { data: null, error };
  }

  if (password.length < 6) {
    const error = new Error("비밀번호는 6자 이상이어야 합니다.");
    notify(error.message);
    return { data: null, error };
  }

  const { data, error } = await client.auth.signUp({
    email,
    password,
    options: {
      emailRedirectTo: `${authRedirectOrigin}${OAUTH_EMAIL_CALLBACK_PATH}`,
      data: {
        name: name || "",
      },
    },
  });

  if (error) {
    console.error("회원가입 실패:", {
      code: error?.code || error?.error_code || "",
      message: error?.message || toErrorText(error),
      status: error?.status || null,
      name: error?.name || "",
      details: error?.details || "",
      hint: error?.hint || "",
    });
    notify(toPublicAuthErrorMessage(error, "signup"));
    return { data, error: error, message: toPublicAuthErrorMessage(error, "signup") };
  }

  if (data?.session?.access_token) {
    // Email confirmation is off for this project, so Supabase already returned
    // a session. Complete the sign-up by syncing the Flask session and login.
    try {
      await syncFlaskLogin(data.session.access_token, data.user || null);
    } catch (syncError) {
      notify(toPublicAuthErrorMessage(syncError, "signin"));
      return { data, error: syncError };
    }
    notify("회원가입이 완료되었습니다. 환영합니다!");
    window.location.href = OAUTH_POST_LOGIN_REDIRECT_PATH;
    return { data, error: null };
  }

  if (data?.user && Array.isArray(data.user.identities) && data.user.identities.length === 0) {
    // With email confirmation on, Supabase answers an address that is already
    // registered with an obfuscated user that has no identities and sends no
    // email. Tell the user instead of waiting for mail that will never arrive.
    if (!quiet) alert(AUTH_SIGNUP_ALREADY_REGISTERED_MESSAGE);
    return { data, error: null, message: AUTH_SIGNUP_ALREADY_REGISTERED_MESSAGE };
  }

  if (data?.user) {
    notify(AUTH_SIGNUP_CONFIRM_EMAIL_SENT_MESSAGE);
    return { data, error: null, message: AUTH_SIGNUP_CONFIRM_EMAIL_SENT_MESSAGE };
  } else {
    notify("회원가입이 완료되었습니다.");
  }

  return { data, error: null };
}

// 로그인 함수
// options.quiet=true → 네이티브 alert 없이 {data, error, message}를 돌려준다.
async function handleSignIn(emailArg, passwordArg, options = {}) {
  const quiet = Boolean(options && options.quiet);
  const notify = (message) => { if (!quiet) alert(message); };
  const client = getSupabaseClient();
  if (!client) return { data: null, error: new Error("Supabase client not initialized") };

  const email = emailArg || valueById("loginEmail") || valueById("email");
  const password = passwordArg || valueById("loginPassword") || valueById("password");

  if (!email || !password) {
    const error = new Error("이메일과 비밀번호를 입력해 주세요.");
    notify(error.message);
    return { data: null, error, message: error.message };
  }

  const { data, error } = await client.auth.signInWithPassword({
    email,
    password,
  });

  if (error) {
    const message = toPublicAuthErrorMessage(error, "signin");
    notify(message);
    return { data, error, message };
  }

  try {
    await syncFlaskLogin(data?.session?.access_token, data?.user || null);
  } catch (syncError) {
    const message = toPublicAuthErrorMessage(syncError, "signin");
    notify(message);
    return { data: null, error: syncError, message };
  }
  await maybeStoreBrowserCredential(email, password);
  notify(`${data.user.email}님, 환영합니다!`);
  return { data, error: null };
}

// Google OAuth 로그인/회원가입 시작 함수
async function handleGoogleOAuth() {
  const client = getSupabaseClient();
  if (!client) return { data: null, error: new Error("Supabase client not initialized") };

  const redirectTo = `${getAuthRedirectOrigin()}${OAUTH_EMAIL_CALLBACK_PATH}`;
  const { data, error } = await client.auth.signInWithOAuth({
    provider: "google",
    options: {
      redirectTo,
    },
  });

  if (error) {
    alert(toPublicAuthErrorMessage(error, "google_oauth"));
    return { data, error };
  }

  return { data, error: null };
}

async function handleForgotPassword(emailArg) {
  const client = getSupabaseClient();
  if (!client) return { data: null, error: new Error("Supabase client not initialized") };

  const email = (emailArg || valueById("loginEmail") || valueById("signupEmail")).trim();
  if (!email) {
    const error = new Error("비밀번호 재설정 메일을 받을 이메일을 입력해 주세요.");
    alert(error.message);
    return { data: null, error };
  }

  const redirectTo = `${getAuthRedirectOrigin()}${OAUTH_LOGIN_PATH}`;
  const { data, error } = await client.auth.resetPasswordForEmail(email, { redirectTo });
  if (error) {
    alert(toPublicAuthErrorMessage(error, "forgot_password"));
    return { data, error };
  }

  alert("비밀번호 재설정 메일을 보냈습니다. 메일함에서 링크를 확인해 주세요.");
  return { data, error: null };
}

async function maybeHandlePasswordRecoveryFlow() {
  if (!isPasswordRecoveryFlow()) return false;

  const newPassword = window.prompt("새 비밀번호를 입력해 주세요. (6자 이상)");
  if (newPassword === null) {
    alert("비밀번호 변경이 취소되었습니다.");
    return true;
  }

  const trimmedPassword = String(newPassword || "").trim();
  if (trimmedPassword.length < AUTH_PASSWORD_MIN_LENGTH) {
    alert(`비밀번호는 ${AUTH_PASSWORD_MIN_LENGTH}자 이상이어야 합니다.`);
    return true;
  }

  const confirmPassword = window.prompt("새 비밀번호를 한 번 더 입력해 주세요.");
  if (confirmPassword === null) {
    alert("비밀번호 변경이 취소되었습니다.");
    return true;
  }
  if (trimmedPassword !== String(confirmPassword || "").trim()) {
    alert("비밀번호 확인 값이 일치하지 않습니다.");
    return true;
  }

  const client = getSupabaseClient();
  if (!client) return true;

  const { error } = await client.auth.updateUser({ password: trimmedPassword });
  if (error) {
    alert(toPublicAuthErrorMessage(error, "password_update"));
    return true;
  }

  try {
    await syncFlaskLogout({ keepalive: true });
  } catch (err) {
    console.warn("비밀번호 변경 후 Flask 세션 종료 실패:", err?.message || err);
  }
  try {
    await client.auth.signOut();
  } catch (err) {
    console.warn("비밀번호 변경 후 Supabase 세션 종료 실패:", err?.message || err);
  }

  window.history.replaceState({}, document.title, OAUTH_LOGIN_PATH);
  const loginPasswordInput = document.getElementById("loginPassword");
  if (loginPasswordInput) loginPasswordInput.value = "";
  alert("비밀번호가 변경되었습니다. 새 비밀번호로 다시 로그인해 주세요.");
  return true;
}

// 로그아웃 함수
async function handleSignOut() {
  const client = getSupabaseClient();
  if (!client) return { error: new Error("Supabase client not initialized") };

  const { error } = await client.auth.signOut();
  if (error) {
    alert(toPublicAuthErrorMessage(error, "signout"));
    return { error };
  }

  await syncFlaskLogout();
  return { error: null };
}

async function silentSignOut(options = {}) {
  const client = getSupabaseClient();
  if (client) {
    try {
      await client.auth.signOut();
    } catch (err) {
      console.warn("Supabase silent sign-out 실패:", err?.message || err);
    }
  }
  try {
    await syncFlaskLogout({ keepalive: !!options.keepalive });
  } catch (err) {
    console.warn("Flask silent sign-out 실패:", err?.message || err);
  }
}

//회원가입/로그인한 정보를 JS로 전달해주는 함수
function bindAuthForms() {
  const signupForm = document.getElementById("signupForm");
  if (signupForm) {
    signupForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const email = valueById("signupEmail");
        const { error } = await handleSignUp();
        if (!error) {
          persistRememberedLoginInfo(email);
          signupForm.reset();
          const rememberedEmail = localStorage.getItem(REMEMBER_LOGIN_EMAIL_KEY) || "";
          if (rememberedEmail) {
            const signupEmailInput = document.getElementById("signupEmail");
            if (signupEmailInput) signupEmailInput.value = rememberedEmail;
          }
        }
      } catch (err) {
        console.error("회원가입 처리 중 예외:", err);
        alert(toPublicAuthErrorMessage(err, "signup"));
      }
    });
  }

  const loginForm = document.getElementById("loginForm");
  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const email = valueById("loginEmail");
        const password = valueById("loginPassword");
        const { error } = await handleSignIn(email, password);
        if (!error) {
          persistRememberedLoginInfo(email);
          window.location.href = "/";
        }
      } catch (err) {
        alert(toPublicAuthErrorMessage(err, "signin"));
      }
    });
  }
}

function bindGoogleOAuthButtons() {
  const buttons = document.querySelectorAll("[data-google-auth]");
  if (!buttons.length) return;

  buttons.forEach((button) => {
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      if (button.disabled) return;
      button.disabled = true;
      try {
        const { error } = await handleGoogleOAuth();
        if (error) {
          button.disabled = false;
        }
      } catch (err) {
        button.disabled = false;
        alert(toPublicAuthErrorMessage(err, "google_oauth"));
      }
    });
  });
}

function bindForgotPasswordLink() {
  const link = document.querySelector("[data-forgot-password]");
  if (!link) return;
  const defaultLabel = (link.textContent || "").trim() || "비밀번호를 잊으셨나요?";

  const setSendingState = (isSending) => {
    forgotPasswordInFlight = isSending;
    link.textContent = isSending ? FORGOT_PASSWORD_SENDING_LABEL : defaultLabel;
    link.classList.toggle("is-disabled", isSending);
    link.setAttribute("aria-disabled", isSending ? "true" : "false");
  };

  link.addEventListener("click", async (event) => {
    event.preventDefault();
    if (forgotPasswordInFlight) return;

    const now = Date.now();
    if (now - forgotPasswordLastSentAt < FORGOT_PASSWORD_COOLDOWN_MS) {
      const remainSec = Math.max(1, Math.ceil((FORGOT_PASSWORD_COOLDOWN_MS - (now - forgotPasswordLastSentAt)) / 1000));
      alert(`재설정 메일은 잠시 후 다시 요청해 주세요. (${remainSec}초 남음)`);
      return;
    }

    setSendingState(true);
    try {
      const { error } = await handleForgotPassword();
      if (!error) {
        forgotPasswordLastSentAt = Date.now();
      }
    } catch (err) {
      alert(toPublicAuthErrorMessage(err, "forgot_password"));
    } finally {
      setSendingState(false);
    }
  });
}

//브라우저에 저장된 supabase 세션을 Flask 세션과 동기화하는 함수
async function syncInitialAuthState() {
  const client = getSupabaseClient();
  if (!client) return false;

  const { data, error } = await client.auth.getSession();
  if (error) {
    console.error("초기 인증 상태 조회 실패:", error.message);
    return false;
  }

  if (data?.session?.access_token) {
    await syncFlaskLogin(data.session.access_token, data?.session?.user || null);
    return true;
  } else {
    await syncFlaskLogout();
    return false;
  }
}

//로그아웃 버튼과 js 클릭 이벤트 연결
function bindLogoutLink() {
  const links = document.querySelectorAll("[data-supabase-logout]");
  if (!links.length) return;

  links.forEach((link) => {
    link.addEventListener("click", async (e) => {
      e.preventDefault();
      try {
        const { error } = await handleSignOut();
        if (!error) {
          window.location.href = "/login";
        }
      } catch (err) {
        alert(toPublicAuthErrorMessage(err, "signout"));
      }
    });
  });
}

// /login#signup 로 진입하면 회원가입 패널을 기본으로 보여주는 함수
// (같은 페이지에서 #signup 해시만 바뀌는 경우에도 동작하도록 hashchange에서도 부른다)
function openSignUpPanelFromHash() {
  if (window.location.pathname !== "/login") return;

  const container = document.getElementById("container");
  if (!container) return;

  if (window.location.hash === "#signup") {
    container.classList.add("right-panel-active");
  } else if (!window.location.hash) {
    container.classList.remove("right-panel-active");
  }
}

function isTrackableApiRequest(input) {
  try {
    const rawUrl = typeof input === "string" ? input : input?.url || "";
    const url = new URL(rawUrl, window.location.href);
    if (url.origin !== window.location.origin) return false;
    return url.pathname.startsWith("/api/") || url.pathname.startsWith("/auth/");
  } catch {
    return false;
  }
}

function bindApiActivityTracking() {
  if (fetchActivityTrackingBound || typeof window.fetch !== "function") return;
  const nativeFetch = window.fetch.bind(window);

  window.fetch = async (...args) => {
    const shouldTrack = isTrackableApiRequest(args[0]);
    if (shouldTrack) resetIdleAutoLogoutTimer();
    try {
      return await nativeFetch(...args);
    } finally {
      if (shouldTrack) resetIdleAutoLogoutTimer();
    }
  };

  fetchActivityTrackingBound = true;
}

async function syncFlaskActivity(force = false) {
  if (!window.APP_CONTEXT?.userId) return;
  if (activitySyncInFlight) return;

  const now = Date.now();
  if (!force && now - lastActivitySyncAt < ACTIVITY_SYNC_MIN_INTERVAL_MS) return;
  lastActivitySyncAt = now;
  activitySyncInFlight = true;

  try {
    const resp = await fetch("/auth/activity", { method: "POST", keepalive: true });
    if (resp.status === 401) {
      throw new Error("session expired");
    }
    if (!resp.ok) {
      throw new Error(`activity sync failed: ${resp.status}`);
    }
  } catch (err) {
    if (String(err?.message || "").includes("session expired")) {
      triggerIdleAutoLogout().catch((logoutErr) => {
        autoLogoutRunning = false;
        console.warn("자동 로그아웃 실패:", logoutErr?.message || logoutErr);
      });
      return;
    }
    console.warn("세션 활동 동기화 실패:", err?.message || err);
  } finally {
    activitySyncInFlight = false;
  }
}

async function triggerIdleAutoLogout() {
  if (autoLogoutRunning) return;
  autoLogoutRunning = true;
  await silentSignOut();
  if (window.location.pathname !== "/login") {
    window.location.href = "/login?reason=idle";
    return;
  }
  autoLogoutRunning = false;
}

function resetIdleAutoLogoutTimer() {
  if (!window.APP_CONTEXT?.userId) return;
  if (inactivityTimerId) {
    window.clearTimeout(inactivityTimerId);
  }
  inactivityTimerId = window.setTimeout(() => {
    triggerIdleAutoLogout().catch((err) => {
      autoLogoutRunning = false;
      console.warn("자동 로그아웃 실패:", err?.message || err);
    });
  }, AUTO_LOGOUT_IDLE_MS);
}

function noteUserActivity() {
  if (!window.APP_CONTEXT?.userId) return;
  resetIdleAutoLogoutTimer();
  syncFlaskActivity().catch((err) => {
    console.warn("세션 활동 동기화 실패:", err?.message || err);
  });
}

function bindIdleAutoLogout() {
  if (!window.APP_CONTEXT?.userId) return;

  const events = ["mousemove", "click", "keydown", "touchstart"];
  events.forEach((name) => {
    window.addEventListener(name, noteUserActivity, { passive: true });
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) noteUserActivity();
  });

  noteUserActivity();
}

function renderAuthNav(hasSession) {
  // CDN-cached HTML may carry the logged-out header for a logged-in
  // visitor (and vice versa); the client session is the source of truth.
  document.querySelectorAll("[data-auth-nav]").forEach((el) => {
    const wantIn = el.getAttribute("data-auth-nav") === "in";
    el.hidden = wantIn !== Boolean(hasSession);
  });
}

function bindLockedNavNotice() {
  const lockedLinks = document.querySelectorAll("[data-locked-nav-link]");
  if (!lockedLinks.length) return;

  lockedLinks.forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      alert("로그인 후 이용 가능합니다.");
      window.location.href = "/login";
    });
  });
}

//DOM이 완전히 로드된 후에 실행됨
document.addEventListener("DOMContentLoaded", async () => {
  getSupabaseClient();
  bindApiActivityTracking();
  bindPasswordVisibilityToggles();
  loadRememberedLoginInfo();
  bindRememberLoginOption();
  bindGoogleOAuthButtons();
  bindForgotPasswordLink();
  // Bind form handlers before any awaited network call so an early submit
  // is always intercepted and credentials never reach the URL via a GET post.
  bindAuthForms();
  bindLogoutLink();
  bindLockedNavNotice();
  openSignUpPanelFromHash();
  window.addEventListener("hashchange", openSignUpPanelFromHash);
  try {
    const inRecoveryFlow = isPasswordRecoveryFlow();
    const hasSession = await syncInitialAuthState();
    renderAuthNav(hasSession || Boolean(window.APP_CONTEXT?.userId));
    if (inRecoveryFlow) {
      await maybeHandlePasswordRecoveryFlow();
    } else if (hasSession && window.location.pathname === OAUTH_LOGIN_PATH) {
      window.location.replace(OAUTH_POST_LOGIN_REDIRECT_PATH);
      return;
    }
  } catch (err) {
    console.error(err?.message || "초기 세션 동기화 중 오류가 발생했습니다.");
  }
  bindIdleAutoLogout();
});

//외부에서 로그인,로그아웃 함수를 사용할 수 있도록 window 객체에 할당
window.supabaseAuth = {
  handleSignUp,
  handleSignIn,
  handleGoogleOAuth,
  handleForgotPassword,
  handleSignOut,
  toPublicAuthErrorMessage,
};
