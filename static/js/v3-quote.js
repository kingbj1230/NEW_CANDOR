/* Candora v3 — "이 수치 인용하기" one-click citation copy.
   Builds a plain-text citation with source, 기준일, sample counts and URL:
     출처: Candora(candora.kr), 기준일 2026-12-29, ... 건수 ..., URL
   Pages can register extra providers via window.CandoraQuote.register(kind, fn)
   or simply put the finished text in a button's data-quote-text attribute. */
(function () {
  "use strict";

  function v3() { return window.CandoraV3 || {}; }
  function today() {
    return typeof v3().todayKstDate === "function" ? v3().todayKstDate() : new Date().toISOString().slice(0, 10);
  }
  function origin() {
    try { return window.location.origin; } catch (_e) { return "https://www.candora.kr"; }
  }
  function safeInt(value) {
    var n = Number(value);
    return Number.isFinite(n) && n > 0 ? Math.round(n) : 0;
  }
  function compact(parts) {
    return parts.filter(function (p) { return p != null && String(p).trim() !== ""; }).join(" · ");
  }

  function globalValue(name) {
    try {
      if (name === "candidateData" && typeof candidateData !== "undefined") return candidateData;
      if (name === "pledgeData" && typeof pledgeData !== "undefined") return pledgeData;
      if (name === "electionSections" && typeof electionSections !== "undefined") return electionSections;
    } catch (_e) {}
    return null;
  }

  function buildPoliticianQuote() {
    var candidate = globalValue("candidateData");
    if (!candidate || !candidate.name) return "";
    var pledges = globalValue("pledgeData") || [];
    var list = Array.isArray(pledges) ? pledges : [];
    var pledgeCount = 0;
    var evaluated = 0;
    var target = 0;
    var sources = 0;
    var seenPledge = {};
    list.forEach(function (p) {
      var id = String((p && p.id) || "");
      if (id && seenPledge[id]) return;
      if (id) seenPledge[id] = true;
      pledgeCount += 1;
      evaluated += safeInt(p && p.evaluated_count);
      target += safeInt(p && p.target_count);
      if (Array.isArray(p && p.sources)) sources += p.sources.length;
    });
    var name = String(candidate.name || "").trim();
    var party = String(candidate.party || "").trim();
    var who = party ? name + "(" + party + ")" : name;
    var words = compact([
      "출처: Candora(candora.kr)",
      "기준일 " + today(),
      who + " 공약 이행 평가",
      pledgeCount ? "공약 " + pledgeCount + "건" : "",
      evaluated && target ? "세부 항목 " + evaluated + "/" + target + "개 평가" : "",
      sources ? "근거 출처 " + sources + "건" : ""
    ]);
    var path = "/politicians/" + encodeURIComponent(String(candidate.id || ""));
    return words + " · " + origin() + path;
  }

  function buildPledgeDetailQuote() {
    var article = document.getElementById("pledgeDetailArticle");
    if (!article) return "";
    var titleEl = article.querySelector(".pledge-detail-head h1");
    var metaEl = article.querySelector(".pledge-detail-meta");
    var scoreEl = article.querySelector(".pledge-detail-scorebox-value");
    if (!titleEl || !String(titleEl.textContent || "").trim()) return "";
    var title = String(titleEl.textContent || "").trim();
    var meta = metaEl ? String(metaEl.textContent || "").trim() : "";
    var score = scoreEl ? String(scoreEl.textContent || "").trim() : "";
    var words = compact([
      "출처: Candora(candora.kr)",
      "기준일 " + today(),
      "공약 「" + title + "」",
      meta,
      score ? "이행 점수 " + score : ""
    ]);
    return words + " · " + origin() + window.location.pathname;
  }

  var providers = {
    politician: buildPoliticianQuote,
    pledgeDetail: buildPledgeDetailQuote
  };

  function register(kind, fn) {
    if (kind && typeof fn === "function") providers[kind] = fn;
  }

  function textFor(button) {
    if (!button) return "";
    var attr = button.getAttribute("data-quote-text");
    if (attr) return attr;
    var kind = button.getAttribute("data-v3-quote");
    var fn = providers[kind];
    if (typeof fn !== "function") return "";
    try { return fn(button) || ""; } catch (_e) { return ""; }
  }

  function handle(button) {
    var text = textFor(button);
    var util = v3();
    if (!text) {
      if (typeof util.toast === "function") util.toast("아직 인용할 수치가 준비되지 않았어요. 잠시 후 다시 눌러 주세요.");
      return;
    }
    if (typeof util.copyText !== "function") return;
    util.copyText(text).then(function (ok) {
      if (typeof util.toast === "function") {
        util.toast(ok ? "인용 문구를 복사했어요: " + text : "복사에 실패했어요. 문구를 길게 눌러 복사해 주세요.");
      }
    });
  }

  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest("[data-v3-quote]") : null;
    if (!btn) return;
    ev.preventDefault();
    handle(btn);
  });

  // Pledge detail: add the quote button next to the share/copy actions once
  // the client-side detail has rendered them.
  function injectPledgeDetailQuote() {
    var article = document.getElementById("pledgeDetailArticle");
    if (!article) return;
    var actions = article.querySelector(".pledge-detail-actions");
    if (!actions || !article.querySelector(".pledge-detail-scorebox")) return;
    if (actions.querySelector('[data-v3-quote="pledgeDetail"]')) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "quote-btn sm";
    btn.setAttribute("data-v3-quote", "pledgeDetail");
    btn.id = "pledgeDetailQuote";
    btn.textContent = "이 수치 인용하기";
    actions.appendChild(btn);
  }

  document.addEventListener("DOMContentLoaded", function () {
    injectPledgeDetailQuote();
    var article = document.getElementById("pledgeDetailArticle");
    if (article && typeof MutationObserver !== "undefined") {
      var observer = new MutationObserver(function () { injectPledgeDetailQuote(); });
      observer.observe(article, { childList: true, subtree: true });
    }
  });

  window.CandoraQuote = {
    register: register,
    buildPoliticianQuote: buildPoliticianQuote,
    buildPledgeDetailQuote: buildPledgeDetailQuote
  };
})();
