/* Candora v3 — header auth (login modal / avatar dropdown), mobile menu and
   shared toast/copy helpers. Uses the existing auth endpoints through
   window.supabaseAuth (userAuth.js) and never changes the backend contract. */
(function () {
  "use strict";

  var byId = function (id) { return document.getElementById(id); };

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function pad2(n) { return (n < 10 ? "0" : "") + n; }

  function fmtDot(iso) {
    var text = String(iso || "").trim();
    if (!text) return "";
    var m = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!m) return text.slice(0, 10);
    return m[1] + "." + m[2] + "." + m[3];
  }

  function fmtKst(iso) {
    var d = iso ? new Date(iso) : new Date();
    if (isNaN(d.getTime())) d = new Date();
    // Display in KST regardless of the device timezone.
    var kst = new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000);
    return kst.getFullYear() + "." + pad2(kst.getMonth() + 1) + "." + pad2(kst.getDate()) +
      " " + pad2(kst.getHours()) + ":" + pad2(kst.getMinutes());
  }

  function fmtKstTime(iso) {
    var d = iso ? new Date(iso) : new Date();
    if (isNaN(d.getTime())) d = new Date();
    var kst = new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000);
    return pad2(kst.getHours()) + ":" + pad2(kst.getMinutes());
  }

  function todayKstDate() {
    var d = new Date();
    var kst = new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000);
    return kst.getFullYear() + "-" + pad2(kst.getMonth() + 1) + "-" + pad2(kst.getDate());
  }

  var toastTimer = null;
  function toast(message) {
    var el = byId("v3Toast");
    if (!el) return;
    el.textContent = String(message || "");
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("show"); }, 2400);
  }

  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      ta.style.top = "0";
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, ta.value.length);
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return Boolean(ok);
    } catch (_err) {
      return false;
    }
  }

  function copyText(text) {
    var value = String(text || "");
    if (navigator.clipboard && window.isSecureContext && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(value)
        .then(function () { return true; })
        .catch(function () { return fallbackCopy(value); });
    }
    return Promise.resolve(fallbackCopy(value));
  }

  window.CandoraV3 = {
    esc: esc,
    pad2: pad2,
    fmtDot: fmtDot,
    fmtKst: fmtKst,
    fmtKstTime: fmtKstTime,
    todayKstDate: todayKstDate,
    toast: toast,
    copyText: copyText
  };

  document.addEventListener("DOMContentLoaded", function () {
    var backdrop = byId("authModalBackdrop");
    var modal = byId("authModal");
    var openBtn = byId("btnOpenLogin");
    var closeBtn = byId("btnAuthClose");
    var loginForm = byId("v3LoginForm");
    var signupForm = byId("v3SignupForm");
    var loginMsg = byId("v3LoginMsg");
    var signupMsg = byId("v3SignupMsg");
    var titleEl = byId("authModalTitle");
    var subEl = byId("authModalSub");
    var footEl = byId("v3AuthFoot");
    var tabLogin = byId("tabAuthLogin");
    var tabSignup = byId("tabAuthSignup");
    var activeTab = "login";

    function setMsg(el, text, ok) {
      if (!el) return;
      el.textContent = String(text || "");
      el.classList.toggle("ok", Boolean(ok));
    }

    function setTab(tab) {
      activeTab = tab === "signup" ? "signup" : "login";
      var isSignup = activeTab === "signup";
      if (loginForm) loginForm.hidden = isSignup;
      if (signupForm) signupForm.hidden = !isSignup;
      if (tabLogin) {
        tabLogin.classList.toggle("active", !isSignup);
        tabLogin.setAttribute("aria-selected", String(!isSignup));
      }
      if (tabSignup) {
        tabSignup.classList.toggle("active", isSignup);
        tabSignup.setAttribute("aria-selected", String(isSignup));
      }
      if (titleEl) titleEl.textContent = isSignup ? "Candora 계정 만들기" : "다시 오신 걸 환영해요";
      if (subEl) subEl.textContent = isSignup
        ? "이메일로 간단히 가입하고 공약 평가에 참여해 보세요."
        : "로그인하고 내 정보와 신고 내역을 확인하세요.";
      if (footEl) {
        footEl.innerHTML = isSignup
          ? '이미 계정이 있으신가요? <button type="button" class="auth-link" data-v3-authtab-jump="login">로그인</button>'
          : '아직 계정이 없으신가요? <button type="button" class="auth-link" data-v3-authtab-jump="signup">회원가입</button>';
      }
      setMsg(loginMsg, "");
      setMsg(signupMsg, "");
    }

    function openModal(tab) {
      if (!backdrop) return;
      setTab(tab || "login");
      backdrop.hidden = false;
      document.body.classList.add("modal-open");
      document.body.style.overflow = "hidden";
      setTimeout(function () {
        var first = activeTab === "signup" ? byId("v3SignupName") : byId("v3LoginEmail");
        if (first) { try { first.focus(); } catch (_e) {} }
      }, 40);
    }

    function closeModal() {
      if (!backdrop) return;
      backdrop.hidden = true;
      document.body.classList.remove("modal-open");
      document.body.style.overflow = "";
    }

    if (openBtn) openBtn.addEventListener("click", function () { openModal("login"); });
    if (closeBtn) closeBtn.addEventListener("click", closeModal);
    if (backdrop) {
      backdrop.addEventListener("click", function (ev) {
        if (ev.target === backdrop) closeModal();
      });
    }
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && backdrop && !backdrop.hidden) closeModal();
    });
    document.querySelectorAll("[data-v3-authtab]").forEach(function (btn) {
      btn.addEventListener("click", function () { setTab(btn.getAttribute("data-v3-authtab")); });
    });
    document.addEventListener("click", function (ev) {
      var jump = ev.target && ev.target.closest ? ev.target.closest("[data-v3-authtab-jump]") : null;
      if (jump) { setTab(jump.getAttribute("data-v3-authtab-jump")); }
    });

    // password visibility toggles
    document.querySelectorAll("[data-v3-pw]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = byId(btn.getAttribute("data-v3-pw"));
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.setAttribute("aria-label", show ? "비밀번호 숨기기" : "비밀번호 보기");
      });
    });

    function messageFor(result, fallback) {
      if (!result) return fallback;
      if (result.message) return result.message;
      var api = window.supabaseAuth || {};
      if (result.error && typeof api.toPublicAuthErrorMessage === "function") {
        try { return api.toPublicAuthErrorMessage(result.error, "signin"); } catch (_e) {}
      }
      return (result.error && result.error.message) || fallback;
    }

    if (loginForm) {
      loginForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var email = (byId("v3LoginEmail") || {}).value ? byId("v3LoginEmail").value.trim() : "";
        var password = (byId("v3LoginPassword") || {}).value || "";
        if (!email || !password) { setMsg(loginMsg, "이메일과 비밀번호를 입력해 주세요."); return; }
        var api = window.supabaseAuth || {};
        if (typeof api.handleSignIn !== "function") { setMsg(loginMsg, "로그인 기능을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."); return; }
        var submit = byId("v3LoginSubmit");
        if (submit) submit.disabled = true;
        setMsg(loginMsg, "로그인 중입니다…", true);
        Promise.resolve(api.handleSignIn(email, password, { quiet: true }))
          .then(function (result) {
            if (result && result.error) {
              setMsg(loginMsg, messageFor(result, "로그인에 실패했습니다. 이메일과 비밀번호를 확인해 주세요."));
              return;
            }
            if (byId("v3LoginKeep") && byId("v3LoginKeep").checked) {
              try { localStorage.setItem("candora_v3_remember_email", email); } catch (_e) {}
            }
            setMsg(loginMsg, "로그인되었습니다. 환영합니다!", true);
            window.location.reload();
          })
          .catch(function (err) { setMsg(loginMsg, (err && err.message) || "로그인 처리 중 오류가 발생했습니다."); })
          .then(function () { if (submit) submit.disabled = false; });
      });
    }

    if (signupForm) {
      signupForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var name = ((byId("v3SignupName") || {}).value || "").trim();
        var email = ((byId("v3SignupEmail") || {}).value || "").trim();
        var pw = (byId("v3SignupPassword") || {}).value || "";
        var pw2 = (byId("v3SignupPassword2") || {}).value || "";
        var agree = byId("v3SignupAgree") && byId("v3SignupAgree").checked;
        if (name.length < 2 || name.length > 12) { setMsg(signupMsg, "닉네임은 2~12자로 입력해 주세요."); return; }
        if (!email || email.indexOf("@") < 1) { setMsg(signupMsg, "올바른 이메일 주소를 입력해 주세요."); return; }
        if (pw.length < 6) { setMsg(signupMsg, "비밀번호는 6자 이상이어야 합니다."); return; }
        if (pw !== pw2) { setMsg(signupMsg, "비밀번호 확인이 일치하지 않습니다."); return; }
        if (!agree) { setMsg(signupMsg, "이용약관 및 개인정보처리방침 동의가 필요합니다."); return; }
        var api = window.supabaseAuth || {};
        if (typeof api.handleSignUp !== "function") { setMsg(signupMsg, "회원가입 기능을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."); return; }
        var submit = byId("v3SignupSubmit");
        if (submit) submit.disabled = true;
        setMsg(signupMsg, "가입 처리 중입니다…", true);
        Promise.resolve(api.handleSignUp(email, pw, name, { quiet: true }))
          .then(function (result) {
            if (result && result.error) {
              setMsg(signupMsg, messageFor(result, "회원가입에 실패했습니다."));
              return;
            }
            var notice = (result && result.message) || "회원가입이 완료되었습니다.";
            setMsg(signupMsg, notice, true);
            if (result && result.data && result.data.session) {
              window.location.reload();
              return;
            }
            setTab("login");
            if (byId("v3LoginEmail")) byId("v3LoginEmail").value = email;
            setMsg(loginMsg, notice, true);
          })
          .catch(function (err) { setMsg(signupMsg, (err && err.message) || "회원가입 처리 중 오류가 발생했습니다."); })
          .then(function () { if (submit) submit.disabled = false; });
      });
    }

    var googleBtn = byId("btnV3Google");
    if (googleBtn) {
      googleBtn.addEventListener("click", function () {
        var api = window.supabaseAuth || {};
        if (typeof api.handleGoogleOAuth !== "function") { setMsg(loginMsg, "Google 로그인을 불러오지 못했습니다."); return; }
        googleBtn.disabled = true;
        Promise.resolve(api.handleGoogleOAuth())
          .catch(function (err) { setMsg(loginMsg, (err && err.message) || "Google 로그인 처리 중 오류가 발생했습니다."); })
          .then(function () { googleBtn.disabled = false; });
      });
    }

    var forgotBtn = byId("btnV3Forgot");
    if (forgotBtn) {
      forgotBtn.addEventListener("click", function () {
        var email = ((byId("v3LoginEmail") || {}).value || "").trim();
        if (!email) { setMsg(loginMsg, "가입한 이메일을 위 칸에 입력한 뒤 눌러 주세요."); return; }
        var api = window.supabaseAuth || {};
        if (typeof api.handleForgotPassword !== "function") return;
        Promise.resolve(api.handleForgotPassword(email)).catch(function (err) {
          setMsg(loginMsg, (err && err.message) || "비밀번호 재설정 요청 중 오류가 발생했습니다.");
        });
      });
    }

    // remember last login email (optional convenience; no password ever stored)
    try {
      var remembered = localStorage.getItem("candora_v3_remember_email");
      if (remembered && byId("v3LoginEmail") && !byId("v3LoginEmail").value) {
        byId("v3LoginEmail").value = remembered;
        if (byId("v3LoginKeep")) byId("v3LoginKeep").checked = true;
      }
    } catch (_e) {}

    // ----- avatar dropdown -----
    var acctBtn = byId("btnAcctMenu");
    var acctMenu = byId("acctMenu");
    function closeAcctMenu() {
      if (!acctMenu) return;
      acctMenu.hidden = true;
      if (acctBtn) acctBtn.setAttribute("aria-expanded", "false");
    }
    if (acctBtn && acctMenu) {
      acctBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var willOpen = acctMenu.hidden;
        acctMenu.hidden = !willOpen;
        acctBtn.setAttribute("aria-expanded", String(willOpen));
      });
      document.addEventListener("click", function (ev) {
        if (!acctMenu.hidden && !acctMenu.contains(ev.target) && ev.target !== acctBtn && !acctBtn.contains(ev.target)) {
          closeAcctMenu();
        }
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape") closeAcctMenu();
      });
    }

    function paintAcct(nickname, email) {
      var name = String(nickname || "").trim() || (String(email || "").split("@")[0] || "내 계정");
      var emailText = String(email || "").trim();
      var initial = (name.charAt(0) || "C").toUpperCase();
      var avatar = byId("acctAvatar");
      var menuAvatar = byId("acctMenuAvatar");
      var nameEl = byId("acctMenuName");
      var emailEl = byId("acctMenuEmail");
      if (avatar) avatar.textContent = initial;
      if (menuAvatar) menuAvatar.textContent = initial;
      if (nameEl) nameEl.textContent = name;
      if (emailEl) emailEl.textContent = emailText;
    }

    // ----- 관리자 전용 '+ 등록' 게이트 (v3.2) -----
    // 헤더의 등록 버튼([data-admin-only])은 비로그인·일반 사용자(role !== 'admin')에게
    // 완전 숨김(hidden)이고, 관리자 계정(role=admin)으로 로그인한 세션에서만 노출한다.
    // 서버 렌더 APP_CONTEXT.isAdmin(_session_is_admin 판정)을 먼저 보고,
    // 프로필 API(/api/mypage/profile)가 관리자(is_admin/role=admin)를 확인해 주면 그것도 반영한다.
    // UI 숨김은 보조 수단이며 등록 페이지·API는 서버에서도 관리자 권한을 검증한다.
    function setAdminGate(flag) {
      var admin = flag === true;
      document.querySelectorAll("[data-admin-only]").forEach(function (el) {
        el.hidden = !admin;
        el.setAttribute("aria-hidden", admin ? "false" : "true");
      });
    }
    var ctx = window.APP_CONTEXT || {};
    setAdminGate(ctx.isAdmin === true);

    if (ctx.userId) {
      var emailForPaint = ctx.email || "";
      paintAcct(emailForPaint ? emailForPaint.split("@")[0] : "내 계정", emailForPaint);
      fetch("/api/mypage/profile", { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (payload) {
          var profile = payload && payload.profile ? payload.profile : null;
          if (profile) paintAcct(profile.nickname, profile.email || emailForPaint);
          var role = String((profile && profile.role) || "").toLowerCase();
          if (payload && (payload.is_admin === true || role === "admin" || role === "super_admin")) {
            setAdminGate(true);
          }
        })
        .catch(function () {});
    }

    // ----- mobile menu drawer -----
    var menuBtn = byId("v3MenuBtn");
    var topnav = byId("v3Topnav");
    if (menuBtn && topnav) {
      menuBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var open = topnav.classList.toggle("open");
        menuBtn.setAttribute("aria-expanded", String(open));
      });
      topnav.addEventListener("click", function (ev) {
        if (ev.target && ev.target.closest && ev.target.closest("a")) {
          topnav.classList.remove("open");
          menuBtn.setAttribute("aria-expanded", "false");
        }
      });
    }
  });
})();
