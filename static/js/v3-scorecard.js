/* Candora v3 — /scorecard (한 장 성적표) and /compare (맞비교 + SNS 공유 카드).
   Every number comes from the public APIs (/api/progress-overview,
   /api/promises?fields=compact). No hard-coded scores. */
(function () {
  "use strict";

  var GRADE_NOTE = "등급 기준(이행률 = 평균점수÷5×100): A+ 80% 이상 · A 70~79.9% · B+ 60~69.9% · B 50~59.9% · C 40~49.9% · D 40% 미만";
  var TOPIC_GROUPS = [
    { label: "경제·재정", keywords: ["재정", "경제"] },
    { label: "복지·보건", keywords: ["복지", "보건"] },
    { label: "교육", keywords: ["교육"] },
    { label: "국방·외교·통일", keywords: ["국방", "통일", "외교"] },
    { label: "정치·행정·사법", keywords: ["정치", "행정", "사법"] },
    { label: "산업·과학기술", keywords: ["산업", "과학", "정보통신"] },
    { label: "노동", keywords: ["노동"] },
    { label: "건설·교통·주거", keywords: ["주거", "건설", "교통"] },
    { label: "환경·기후", keywords: ["환경", "기후"] },
    { label: "농림·수산", keywords: ["농림", "수산", "농민"] },
  ];

  var model = { terms: [], persons: [], personByTermCe: {}, byCe: {}, loaded: false };

  function $(id) { return document.getElementById(id); }
  function esc(v) {
    return window.CandoraV3 && window.CandoraV3.esc ? window.CandoraV3.esc(v) : String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function fmtDot(iso) {
    return window.CandoraV3 && window.CandoraV3.fmtDot ? window.CandoraV3.fmtDot(iso) : String(iso || "").slice(0, 10);
  }
  function today() {
    return window.CandoraV3 && window.CandoraV3.todayKstDate ? window.CandoraV3.todayKstDate() : new Date().toISOString().slice(0, 10);
  }
  function toast(msg) {
    if (window.CandoraV3 && window.CandoraV3.toast) window.CandoraV3.toast(msg);
  }
  function safeImageUrl(value) {
    var url = String(value || "").trim();
    if (/^https?:\/\//i.test(url)) return url;
    if (url.charAt(0) === "/" && url.charAt(1) !== "/") return url;
    return "";
  }
  function fmtScore(v) {
    var n = Number(v);
    if (!Number.isFinite(n)) return "-";
    return String(parseFloat(n.toFixed(2)));
  }
  function fmtInt(v) {
    var n = Number(v);
    return Number.isFinite(n) ? Math.round(n).toLocaleString("ko-KR") : "0";
  }
  function pctOf(score) {
    var n = Number(score);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(100, (n / 5) * 100));
  }
  function band(pct) {
    if (pct >= 80) return { g: "A+", c: "#0B7A54", bg: "#E1F2E9", label: "탁월" };
    if (pct >= 70) return { g: "A", c: "#0F8A5F", bg: "#E6F4EC", label: "우수" };
    if (pct >= 60) return { g: "B+", c: "#2463D4", bg: "#E9F0FD", label: "양호" };
    if (pct >= 50) return { g: "B", c: "#B2720B", bg: "#FAF0DA", label: "보통" };
    if (pct >= 40) return { g: "C", c: "#C05A2E", bg: "#F9EDE5", label: "미흡" };
    return { g: "D", c: "#BC3B2E", bg: "#F9E8E5", label: "부족" };
  }
  function termNo(title) {
    var m = String(title || "").match(/제\s*(\d+)\s*대/);
    return m ? m[1] : "";
  }

  function apiGet(url, signal) {
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" }, signal: signal }).then(function (r) {
      if (!r.ok) throw new Error("api failed: " + url);
      return r.json();
    });
  }

  // The overview may be a precomputed/CDN snapshot without dates. Fetch
  // only the selected term(s) whose dates are missing, after rendering the
  // main card, and accept a date only when the scored snapshot agrees.
  function loadSelectedEvaluationDates(terms, onUpdate) {
    var seen = {};
    var missing = terms.filter(function (t) {
      if (!t || t.latestEvaluationDate || t.dateState || seen[t.ce]) return false;
      seen[t.ce] = true;
      t.dateState = "pending";
      return true;
    });
    if (!missing.length) return Promise.resolve();
    var url = "/api/progress-evaluation-dates?" + missing.map(function (t) {
      return "ce=" + encodeURIComponent(t.ce);
    }).join("&");
    // A stalled lookup must not disable sharing indefinitely. The visible
    // unknown fallback remains available if the scoped request times out.
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timer;
    var deadline = new Promise(function (_resolve, reject) {
      timer = setTimeout(function () {
        if (controller) controller.abort();
        reject(new Error("evaluation date timeout"));
      }, 20000);
    });
    return Promise.race([apiGet(url, controller ? controller.signal : undefined), deadline]).then(function (payload) {
      var rows = Array.isArray(payload?.rows) ? payload.rows : [];
      missing.forEach(function (t) {
        var row = rows.find(function (r) { return String(r.candidate_election_id) === t.ce; });
        if (row && row.avg_progress != null &&
            Number(row.target_count) === t.target &&
            Number(row.evaluated_count) === t.evaluated &&
            Number(row.avg_progress) === t.score &&
            /^\d{4}-\d{2}-\d{2}$/.test(String(row.latest_evaluation_date || ""))) {
          t.latestEvaluationDate = String(row.latest_evaluation_date);
        }
        t.dateState = "done";
      });
    }).catch(function () {
      missing.forEach(function (t) { t.dateState = "done"; });
    }).then(function () {
      clearTimeout(timer);
      // Resolve into the matching term objects, never whichever pair happened
      // to be visible when the network response arrived.
      if (onUpdate) onUpdate();
    });
  }

  function datesPending(terms) {
    return terms.some(function (t) { return t && t.dateState === "pending"; });
  }

  function buildModel(progressPayload, promisesPayload) {
    var rows = Array.isArray(progressPayload?.rows) ? progressPayload.rows : [];
    var promises = Array.isArray(promisesPayload?.promises) ? promisesPayload.promises : [];
    var byCe = {};
    promises.forEach(function (p) {
      var key = String(p?.candidate_election_id || "");
      if (!key) return;
      if (!byCe[key]) byCe[key] = [];
      byCe[key].push(p);
    });
    var electedPresidents = rows.filter(function (row) {
      var type = String(row?.election_type || "");
      var isAssembly = type.indexOf("국회") !== -1 || type.indexOf("총선") !== -1;
      return !isAssembly && String(row?.result || "") === "당선";
    }).sort(function (a, b) {
      return String(b.election_date || "").localeCompare(String(a.election_date || ""));
    });
    var winners = electedPresidents.filter(function (row) {
      return Number(row?.evaluated_count || 0) > 0 && row?.avg_progress != null;
    });
    var terms = winners.map(function (row) {
      var ce = String(row.candidate_election_id || "");
      var list = (byCe[ce] || []).slice().sort(function (a, b) {
        return Number(a?.pledge_sort_order || 0) - Number(b?.pledge_sort_order || 0);
      });
      var score = Number(row.avg_progress);
      var pct = Math.round(pctOf(score) * 10) / 10;
      var evaluated = Number(row.evaluated_count || 0);
      var target = Number(row.target_count || 0);
      var pledgeCount = list.length;
      var buckets = { done: 0, adv: 0, part: 0, none: 0 };
      var evaluatedPledges = 0;
      list.forEach(function (p) {
        if (Number(p?.evaluated_count || 0) <= 0) return;
        evaluatedPledges += 1;
        var rate = Number(p?.progress_rate);
        if (!Number.isFinite(rate)) return;
        if (rate >= 5) buckets.done += 1;
        else if (rate >= 3) buckets.adv += 1;
        else if (rate >= 1) buckets.part += 1;
        else buckets.none += 1;
      });
      var termState = window.CandoraTermStatus ? window.CandoraTermStatus.termState(row.term_end, today()) : "unknown";
      var scoreStatus = window.CandoraTermStatus ? window.CandoraTermStatus.endedScoreLabel(score, evaluated > 0, row.term_end, today()) : "";
      return {
        ce: ce,
        candidateId: String(row.candidate_id || ""),
        name: String(row.candidate_name || "정치인"),
        party: String(row.party || ""),
        electionTitle: String(row.election_title || ""),
        electionDate: String(row.election_date || ""),
        latestEvaluationDate: /^\d{4}-\d{2}-\d{2}$/.test(String(row.latest_evaluation_date || "")) ? String(row.latest_evaluation_date) : "",
        image: String(row.candidate_image || ""),
        score: score,
        pct: pct,
        band: band(pct),
        evaluated: evaluated,
        target: target,
        pledgeCount: pledgeCount,
        evaluatedPledges: evaluatedPledges,
        pledges: list,
        buckets: buckets,
        termEnd: row.term_end || "",
        termState: termState,
        scoreStatus: scoreStatus,
        isCurrent: termState === "ongoing",
        statusLabel: termState === "ended" ? "종료 임기" : termState === "ongoing" ? "임기 중" : "임기 확인 불가",
      };
    });
    model.terms = terms;
    model.byCe = {};
    terms.forEach(function (t) { model.byCe[t.ce] = t; });
    // v3.2 — 인물(정치인) 1명당 1건 묶기: 같은 인물의 여러 임기(박정희 제5~7대, 이승만 제2~3대)를 묶는다.
    // 대표(기본) 임기는 평가 완료 임기 중 가장 최신(예: 박정희 제7대, 이승만 제3대).
    var persons = [];
    var byPerson = {};
    var personByTermCe = {};
    terms.forEach(function (t) {
      var key = t.candidateId || t.name;
      var p = byPerson[key];
      if (!p) {
        p = { key: key, name: t.name, party: t.party, candidateId: t.candidateId, terms: [] };
        byPerson[key] = p;
        persons.push(p);
      }
      p.terms.push(t);
      personByTermCe[t.ce] = p;
    });
    persons.forEach(function (p) {
      p.terms.sort(function (a, b) {
        return String(a.electionDate || "").localeCompare(String(b.electionDate || ""));
      });
      p.primary = p.terms[p.terms.length - 1];
      p.multi = p.terms.length > 1;
      var nos = p.terms.map(function (t) { return parseInt(termNo(t.electionTitle), 10); }).filter(function (n) { return Number.isFinite(n); });
      var contiguous = nos.length > 1 && nos.every(function (n, i) { return i === 0 || n === nos[i - 1] + 1; });
      p.range = nos.length
        ? (nos.length > 1
          ? (contiguous ? "제" + nos[0] + "~" + nos[nos.length - 1] + "대" : nos.map(function (n) { return "제" + n + "대"; }).join("·"))
          : "제" + nos[0] + "대")
        : p.primary.electionTitle;
      p.rangeShort = nos.length
        ? (nos.length > 1
          ? (contiguous ? nos[0] + "~" + nos[nos.length - 1] + "대" : nos.join("·") + "대")
          : nos[0] + "대")
        : "";
    });
    model.persons = persons;
    model.personByTermCe = personByTermCe;
    model.personByKey = byPerson;
    model.loaded = true;
  }

  function termStats(t) {
    var evalRate = t.target > 0 ? Math.round((t.evaluated / t.target) * 100) : 0;
    return [
      { k: "평가 항목", v: fmtInt(t.evaluated) + "<em>/" + fmtInt(t.target) + "</em>", s: evalRate + "% 평가 완료", c: "var(--ink-2)" },
      { k: "완료 (공약 평균 5.0)", v: t.buckets.done + "<em>건</em>", s: "공약 평균 구간 기준", c: "#0F8A5F" },
      { k: t.termState === "ended" ? "3.0점 이상·5.0점 미만" : "이행 (3.0~4.9)", v: t.buckets.adv + "<em>건</em>", s: "공약 평균 구간 기준", c: "#2463D4" },
      { k: t.termState === "ended" ? "3.0점 미만" : "부분·미이행 (3.0 미만)", v: (t.buckets.part + t.buckets.none) + "<em>건</em>", s: t.termState === "ended" ? "1.0점 이상 " + t.buckets.part + " · 1.0점 미만 " + t.buckets.none : "부분 " + t.buckets.part + " · 미이행 " + t.buckets.none, c: "#B2720B" },
    ];
  }

  function gaugeSvg(pct, color, score) {
    var r = 72, cx = 100, cy = 112;
    var len = Math.PI * r;
    var off = len * (1 - Math.min(100, Math.max(0, pct)) / 100);
    var theta = Math.PI * (1 - Math.min(100, pct) / 100);
    var kx = cx + r * Math.cos(theta), ky = cy - r * Math.sin(theta);
    var ticks = "";
    for (var i = 0; i <= 5; i += 1) {
      var a = Math.PI * (1 - i / 5);
      var x1 = cx + (r - 12) * Math.cos(a), y1 = cy - (r - 12) * Math.sin(a);
      var x2 = cx + (r - 7) * Math.cos(a), y2 = cy - (r - 7) * Math.sin(a);
      ticks += '<line x1="' + x1.toFixed(1) + '" y1="' + y1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) + '" stroke="#D8D3C6" stroke-width="1.6" stroke-linecap="round"/>';
    }
    return '<svg class="gauge-svg" viewBox="0 0 200 142" role="img" aria-label="평균 이행률 ' + pct.toFixed(1) + '%">' +
      '<path class="g-track" d="M 28 112 A 72 72 0 0 1 172 112"/>' + ticks +
      '<path class="g-val" d="M 28 112 A 72 72 0 0 1 172 112" style="stroke:' + color + "; stroke-dasharray:" + len.toFixed(1) + "; stroke-dashoffset:" + off.toFixed(1) + '"/>' +
      '<circle class="g-knob" cx="' + kx.toFixed(1) + '" cy="' + ky.toFixed(1) + '" r="6.5" fill="' + color + '"/>' +
      '<text class="g-tick" x="17" y="132" text-anchor="middle">0</text>' +
      '<text class="g-tick" x="183" y="132" text-anchor="middle">5</text>' +
      '<text class="g-label" x="100" y="66" text-anchor="middle">평균 이행률</text>' +
      '<text class="g-big" x="100" y="98" text-anchor="middle">' + pct.toFixed(1) + '%</text>' +
      '<text class="g-sub" x="100" y="116" text-anchor="middle">' + fmtScore(score) + " / 5.00점</text></svg>";
  }

  function scorecardQuoteText(t) {
    var words = [
      "출처: Candora(candora.kr)",
      "조회일 " + today(),
      shareEvaluationDate(t),
      t.name + " " + t.electionTitle + " 공약 이행 평가",
      "평균 " + fmtScore(t.score) + "/5점 (" + t.pct.toFixed(1) + "%, 등급 " + t.band.g + ")",
      "공약 " + fmtInt(t.pledgeCount) + "건",
      "세부 항목 " + fmtInt(t.evaluated) + "/" + fmtInt(t.target) + "개 평가",
    ];
    return words.join(", ") + " · " + window.location.origin + "/scorecard?ce=" + encodeURIComponent(t.ce);
  }

  /* ================= SCORECARD VIEW ================= */

  function currentTermFromUrl() {
    var params = new URLSearchParams(window.location.search || "");
    var ce = String(params.get("ce") || "").trim();
    if (ce && model.byCe[ce]) return model.byCe[ce];
    var cid = String(params.get("c") || "").trim();
    if (cid) {
      var byCand = model.terms.filter(function (t) { return t.candidateId === cid; })[0];
      if (byCand) return byCand;
    }
    return model.terms[0] || null;
  }

  function renderPersonStrip(active) {
    var strip = $("personStrip");
    if (!strip) return;
    // 인물 1명당 칩 1개(다임기 인물은 임기 범위 표기). 현재 인물 칩은 현재 보고 있는 임기를 유지한다.
    var activePerson = model.personByTermCe[active.ce] || null;
    strip.innerHTML = (model.persons || []).map(function (p) {
      var isActive = activePerson && p.key === activePerson.key;
      var target = isActive ? active : p.primary;
      return '<button type="button" class="pchip ' + (isActive ? "active" : "") + '" data-ce="' + esc(target.ce) + '" aria-pressed="' + (isActive ? "true" : "false") + '">' +
        '<span class="pchip-initial" aria-hidden="true">' + esc(p.name.charAt(0)) + "</span>" +
        esc(p.name) + " <small>" + esc(p.rangeShort || ((termNo(p.primary.electionTitle) ? termNo(p.primary.electionTitle) + "대" : p.primary.electionTitle))) + "</small></button>";
    }).join("");
    // 현재 인물 칩이 보이도록 가로 스트립을 중앙 정렬
    var actChip = strip.querySelector(".pchip.active");
    if (actChip && strip.clientWidth > 0) {
      var sr = strip.getBoundingClientRect(), cr = actChip.getBoundingClientRect();
      strip.scrollLeft += (cr.left - sr.left) - (sr.width - cr.width) / 2;
    }
  }

  var activeScorecardCe = "";

  function updateScorecardDate(term) {
    if (!term || activeScorecardCe !== term.ce) return;
    var termEl = $("scTerm");
    if (termEl) termEl.textContent = "선거일 " + fmtDot(term.electionDate) + " · " + term.statusLabel + " · " + shareEvaluationDate(term);
    var quoteBtn = $("scQuoteBtn");
    if (quoteBtn) {
      quoteBtn.setAttribute("data-quote-text", scorecardQuoteText(term));
      quoteBtn.disabled = datesPending([term]);
    }
  }

  function renderScorecard(term) {
    if (!term) return;
    activeScorecardCe = term.ce;
    loadSelectedEvaluationDates([term], function () { updateScorecardDate(term); });
    updateScorecardDate(term);
    renderPersonStrip(term);
    var person = model.personByTermCe[term.ce] || null;
    // 상세 성적표 맨 위 [제N대] 임기 전환 칩 — 임기가 2개 이상인 인물만 노출 (단임 인물은 미노출)
    var termbar = $("scTermbar");
    var scCard = $("scCard");
    if (scCard) scCard.classList.toggle("has-terms", Boolean(person && person.multi));
    if (termbar) {
      if (person && person.multi) {
        termbar.hidden = false;
        termbar.innerHTML = '<span class="stb-label">임기</span><div class="term-chips" role="tablist" aria-label="' + esc(person.name) + ' 임기 선택">' +
          person.terms.map(function (x) {
            var on = x.ce === term.ce;
            var no = termNo(x.electionTitle);
            return '<button type="button" class="term-chip ' + (on ? "active" : "") + '" role="tab" aria-selected="' + (on ? "true" : "false") + '" data-term-switch="' + esc(x.ce) + '" aria-label="' + esc(person.name) + " 제" + esc(no) + '대 성적표 보기"><b>제' + esc(no) + '대</b><span>' + x.pct.toFixed(1) + "%</span></button>";
          }).join("") + "</div>";
      } else {
        termbar.hidden = true;
        termbar.innerHTML = "";
      }
    }
    var crumb = $("scCrumbName");
    if (crumb) crumb.textContent = term.name + (termNo(term.electionTitle) ? " (제" + termNo(term.electionTitle) + "대)" : "");
    var photo = $("scPhoto");
    var fallback = $("scPhotoFallback");
    var img = safeImageUrl(term.image);
    if (photo && fallback) {
      if (img) {
        photo.hidden = false;
        fallback.hidden = true;
        photo.src = img;
        photo.alt = term.name;
      } else {
        photo.hidden = true;
        fallback.hidden = false;
        fallback.textContent = term.name.charAt(0);
      }
    }
    var badge = $("scBadge");
    if (badge) badge.textContent = term.isCurrent ? "현 대통령 · 임기 중" : term.statusLabel;
    var nameEl = $("scName");
    if (nameEl) nameEl.textContent = term.name;
    var gradeEl = $("scGrade");
    if (gradeEl) {
      gradeEl.textContent = term.band.g;
      gradeEl.title = GRADE_NOTE + " · " + term.band.label;
      gradeEl.style.setProperty("--c", term.band.c);
      gradeEl.style.setProperty("--cbg", term.band.bg);
    }
    var metaEl = $("scMeta");
    if (metaEl) metaEl.textContent = [term.electionTitle, term.party].filter(Boolean).join(" · ");
    var chipsEl = $("scChips");
    if (chipsEl) {
      chipsEl.innerHTML =
        '<span class="src-chip num">공약 ' + fmtInt(term.pledgeCount) + "건</span>" +
        '<span class="src-chip num">세부 항목 ' + fmtInt(term.evaluated) + "/" + fmtInt(term.target) + "개 평가</span>" +
        '<span class="src-chip ' + (term.termState === "ended" ? "ok" : "num") + '">' + esc(term.statusLabel) + "</span>" +
        (term.scoreStatus ? '<span class="src-chip num">이행 상태 · ' + esc(term.scoreStatus) + "</span>" : "") +
        '<span class="src-chip num">등급 ' + esc(term.band.g) + " · " + esc(term.band.label) + "</span>";
    }
    var gauge = $("scGauge");
    if (gauge) gauge.innerHTML = gaugeSvg(term.pct, term.band.c, term.score);
    var metrics = $("scMetrics");
    if (metrics) {
      metrics.innerHTML = termStats(term).map(function (m) {
        return '<div class="metric"><small><i style="--c:' + m.c + '"></i>' + esc(m.k) + '</small><b class="num">' + m.v + "</b><span>" + esc(m.s) + "</span></div>";
      }).join("");
    }
    var caution = $("scCautionText");
    if (caution) {
      caution.innerHTML = "<b>비교 주의:</b> " + esc(term.name) + "은(는) <b>" + esc(term.statusLabel) + "</b> 기준입니다. " +
        (term.termState === "unknown" ? "임기 종료일이 확인되지 않아 " : term.isCurrent ? "임기 중 대통령은 종료 임기와 평가 시점이 달라 " : "종료 임기 대통령은 임기 중 대통령과 평가 시점이 달라 ") +
        "단순 비교에 주의하세요. 표본: 공약 <b>" + fmtInt(term.pledgeCount) + "건</b> · 세부 항목 <b>" + fmtInt(term.target) + "개</b> 중 <b>" + fmtInt(term.evaluated) + "개</b> 평가.";
    }
    var cmpLink = $("scCompareLink");
    if (cmpLink) {
      var other = model.terms.filter(function (t) { return t.ce !== term.ce; })[0];
      cmpLink.href = "/compare?a=" + encodeURIComponent(term.ce) + (other ? "&b=" + encodeURIComponent(other.ce) : "");
    }
    var detailLink = $("scDetailLink");
    if (detailLink) detailLink.href = "/politicians/" + encodeURIComponent(term.candidateId);
    var sub = $("plSub");
    if (sub) sub.textContent = term.name + " · " + term.electionTitle + " · 공약 " + fmtInt(term.pledgeCount) + "건 · 세부 항목 " + fmtInt(term.evaluated) + "/" + fmtInt(term.target) + "개 평가 · 평균 " + fmtScore(term.score) + "/5점";

    var listEl = $("pledgeList");
    if (listEl) {
      if (!term.pledges.length) {
        listEl.innerHTML = '<p class="empty-note">등록된 공약 정보를 불러오지 못했습니다. 잠시 후 다시 확인해 주세요.</p>';
      } else {
        listEl.innerHTML = term.pledges.map(function (p, i) {
          var evaluated = Number(p?.evaluated_count || 0) > 0;
          var rate = Number(p?.progress_rate);
          var pct = evaluated && Number.isFinite(rate) ? Math.round(pctOf(rate) * 10) / 10 : null;
          var b = pct == null ? null : band(pct);
          var scoreTxt = pct == null
            ? '<span class="pl-score" style="--c:var(--muted)">미평가</span>'
            : '<span class="pl-score" style="--c:' + b.c + '">' + fmtScore(rate) + "점 · " + pct.toFixed(1) + "%</span>";
          var endedLabel = window.CandoraTermStatus ? window.CandoraTermStatus.endedScoreLabel(pct == null ? null : rate, pct != null, term.termEnd, today()) : "";
          var quote = "출처: Candora(candora.kr), 조회일 " + today() + ", " + term.name + " '" + (p.promise_title || "") + "' 공약 · " +
            (pct == null ? "미평가" : "평균 " + fmtScore(rate) + "/5점 (" + pct.toFixed(1) + "%)") +
            " · 세부 항목 " + fmtInt(p.evaluated_count) + "/" + fmtInt(p.target_count) + "개 평가 · " +
            window.location.origin + "/promises/" + encodeURIComponent(String(p.pledge_id || ""));
          return '<details class="pledge" data-v32-pledge="' + esc(String(p.pledge_id || "")) + '">' +
            '<summary class="pl-sum">' +
              '<span class="pl-no num">' + (i + 1 < 10 ? "0" : "") + (i + 1) + "</span>" +
              '<span class="pl-main">' +
                '<span class="pl-title">' + esc(p.promise_title || "공약") + "</span>" +
                '<span class="pl-meta"><span class="cat">' + esc(p.category || "미분류") + "</span>" +
                  "<span>세부 항목 " + fmtInt(p.evaluated_count) + "/" + fmtInt(p.target_count) + "개 평가</span>" + scoreTxt + (endedLabel && endedLabel !== "미평가" ? '<span class="src-chip num">' + esc(endedLabel) + "</span>" : "") + "</span>" +
                (pct == null ? '<span class="pl-dist"><i style="width:100%;background:#E4E7EC"></i></span>'
                  : '<span class="pl-dist"><i style="width:' + pct.toFixed(1) + "%;background:" + b.c + '"></i></span>') +
              "</span>" +
              '<span class="pl-caret" aria-hidden="true">⌄</span>' +
            '</summary><div class="v32-pledge-evidence"><div data-v32-evidence role="status" aria-live="polite">공약 자료를 불러오는 중입니다.</div>' +
            '<button type="button" class="quote-btn sm" data-v3-quote="attr" data-quote-text="' + esc(quote) + '">인용</button></div></details>';
        }).join("");
        listEl._term = term;
        bindEvidence(listEl);
        var requestedPledge = new URLSearchParams(window.location.search || "").get("pledge");
        if (requestedPledge) Array.prototype.forEach.call(listEl.querySelectorAll("details[data-v32-pledge]"), function(d) { if (d.getAttribute("data-v32-pledge") === requestedPledge) { d.open = true; d.scrollIntoView({block: "start"}); } });
      }
    }
  }

  function evidenceSourceList(items) {
    return (Array.isArray(items) ? items : []).map(function (row) {
      if (!row || typeof row !== "object") return "";
      var src = row.source && typeof row.source === "object" ? row.source : row;
      var rawUrl = String(src.url || src.source_url || src.link || row.url || "");
      var url = /^https?:\/\//i.test(rawUrl) ? rawUrl : "";
      var label = String(src.title || src.name || src.source_title || row.title || url || "출처");
      return '<li>' + (url ? '<a class="v3-link" target="_blank" rel="noopener noreferrer" href="' + esc(url) + '">' + esc(label) + '</a>' : esc(label)) + '</li>';
    }).join("");
  }
  function evidenceLeaves(nodes, path, out) {
    (Array.isArray(nodes) ? nodes : []).forEach(function (node) {
      if (!node || typeof node !== "object") return;
      var label = String(node.text || node.name || "").trim();
      var children = Array.isArray(node.children) ? node.children : [];
      if (children.length) evidenceLeaves(children, label ? path.concat(label) : path, out);
      else if (label) out.push({node: node, path: path, label: label});
    });
    return out;
  }
  function bindEvidence(list) {
    Array.prototype.forEach.call(list.querySelectorAll('details[data-v32-pledge]'), function (d) {
      d.addEventListener("toggle", function () {
        if (!d.open) return;
        Array.prototype.forEach.call(list.querySelectorAll("details[data-v32-pledge][open]"), function(other) { if (other !== d) other.open = false; });
        if (d.dataset.loaded) return;
        var id = d.getAttribute("data-v32-pledge");
        var panel = d.querySelector("[data-v32-evidence]");
        if (!id || !panel) return;
        d.dataset.loaded = "1";
        apiGet("/api/promises/" + encodeURIComponent(id) + "?history=latest").then(function (p) {
          var pledge = p && p.pledge;
          if (!pledge || String(pledge.id || pledge.pledge_id) !== id) throw new Error("pledge missing");
          var leaves = evidenceLeaves(pledge.goals, [], []);
          var sources = evidenceSourceList(pledge.sources);
          panel.innerHTML = '<p class="section-note">평가 대상 ' + fmtInt(pledge.target_count) + '개 중 ' + fmtInt(pledge.evaluated_count) + '개 평가</p>' +
            (leaves.length ? leaves.map(function (entry) {
              var n = entry.node, raw = n.progress_rate, valid = raw !== null && raw !== undefined && raw !== "" && Number.isFinite(Number(raw));
              var score = valid ? fmtScore(Number(raw) > 5 ? Number(raw) / 20 : Number(raw)) + "/5점" : "점수 없음";
              var src = evidenceSourceList(n.progress_sources || n.sources);
              return '<div class="leaf"><p class="section-note">' + esc(entry.path.join(" › ")) + '</p><div class="v32-leaf-head"><b>' + esc(entry.label) + '</b><span>' + esc(score) + '</span></div>' + (n.progress_reason ? '<p>' + esc(n.progress_reason) + '</p>' : '') + (src ? '<ul>' + src + '</ul>' : valid ? '<p class="section-note">연결된 평가 근거 없음</p>' : '') + '</div>';
            }).join("") : '<p class="empty-note">등록된 세부 자료가 없습니다.</p>') +
            (sources ? '<p class="section-note">공약 원문 출처</p><ul>' + sources + '</ul>' : '') +
            (pledge.raw_text ? '<details class="v32-raw"><summary>공약 원문 보기</summary><div>' + esc(pledge.raw_text) + '</div></details>' : '');
        }).catch(function () { delete d.dataset.loaded; panel.textContent = "자료를 불러오지 못했습니다. 접었다가 다시 펼쳐 주세요."; });
      });
    });
  }

  /* ================= COMPARE VIEW ================= */

  var compareState = { a: "", b: "", shape: "square" };

  function fillSelects() {
    var a = $("cmpA"), b = $("cmpB");
    if (!a || !b) return;
    // 맞비교 선택기도 인물 1명당 1개 옵션 (15개 임기 → 12명). value는 대표(기본) 임기 ce.
    var opts = (model.persons || []).map(function (p) {
      return '<option value="' + esc(p.primary.ce) + '">' + esc(p.name + " · " + p.range) + "</option>";
    }).join("");
    a.innerHTML = opts;
    b.innerHTML = opts;
    var pa = model.personByTermCe[compareState.a];
    var pb = model.personByTermCe[compareState.b];
    a.value = pa ? pa.primary.ce : "";
    b.value = pb ? pb.primary.ce : "";
  }

  function compareParams() {
    var params = new URLSearchParams(window.location.search || "");
    var list = model.terms;
    if (!list.length) return;
    var aCe = String(params.get("a") || "").trim();
    var bCe = String(params.get("b") || "").trim();
    if (!model.byCe[aCe]) aCe = list[0].ce;
    if (!model.byCe[bCe] || bCe === aCe) {
      var other = list.filter(function (t) { return t.ce !== aCe; })[0];
      bCe = other ? other.ce : aCe;
    }
    var pa = model.personByTermCe[aCe], pb = model.personByTermCe[bCe];
    if (pa && pb && pa.key === pb.key) {
      var another = (model.persons || []).filter(function (p) { return p.key !== pa.key; })[0];
      if (another) bCe = another.primary.ce;
    }
    compareState.a = aCe;
    compareState.b = bCe;
  }

  function groupAvg(term, group) {
    var list = (term.pledges || []).filter(function (p) {
      if (Number(p?.evaluated_count || 0) <= 0) return false;
      var category = String(p?.category || "");
      return group.keywords.some(function (k) { return category.indexOf(k) !== -1; });
    });
    if (!list.length) return null;
    var sum = 0, n = 0;
    list.forEach(function (p) {
      var rate = Number(p.progress_rate);
      if (Number.isFinite(rate)) { sum += rate; n += 1; }
    });
    if (!n) return null;
    return Math.round(pctOf(sum / n) * 10) / 10;
  }

  function compareSummaryText(A, B) {
    return "출처: Candora(candora.kr), 조회일 " + today() + ", " + A.name + " vs " + B.name + " 공약 이행 비교, " +
      A.name + " " + fmtScore(A.score) + "/5점 (" + A.pct.toFixed(1) + "%, " + A.band.g + ", 공약 " + fmtInt(A.pledgeCount) + "건·세부 " + fmtInt(A.evaluated) + "/" + fmtInt(A.target) + ", " + shareEvaluationDate(A) + ") · " +
      B.name + " " + fmtScore(B.score) + "/5점 (" + B.pct.toFixed(1) + "%, " + B.band.g + ", 공약 " + fmtInt(B.pledgeCount) + "건·세부 " + fmtInt(B.evaluated) + "/" + fmtInt(B.target) + ", " + shareEvaluationDate(B) + ") · " +
      window.location.origin + "/compare?a=" + encodeURIComponent(A.ce) + "&b=" + encodeURIComponent(B.ce);
  }

  function renderCompare() {
    var A = model.byCe[compareState.a], B = model.byCe[compareState.b];
    if (!A || !B) return;
    fillSelects();

    var hero = function (t, side) {
      var color = side === "a" ? "var(--series-a)" : "var(--series-b)";
      var img = safeImageUrl(t.image);
      // 다임기 인물만 맞비교 카드에 [제N대] 임기 전환 칩 노출 (단임 인물은 미노출)
      var p = model.personByTermCe[t.ce];
      var termChips = (p && p.multi)
        ? '<div class="ch-terms" role="tablist" aria-label="' + esc(p.name) + ' 임기 선택">' +
          p.terms.map(function (x) {
            var on = x.ce === t.ce;
            var no = termNo(x.electionTitle);
            return '<button type="button" class="ch-term ' + (on ? "active" : "") + '" role="tab" aria-selected="' + (on ? "true" : "false") + '" data-cmp-term="' + side + ":" + esc(x.ce) + '" aria-label="' + esc(p.name) + " 제" + esc(no) + '대 비교">제' + esc(no) + "대</button>";
          }).join("") + "</div>"
        : "";
      return '<div class="cmp-hero ' + side + '" style="--sc:' + color + '">' +
        '<div class="ch-photo-wrap">' + (img
          ? '<img src="' + esc(img) + '" alt="' + esc(t.name) + '" width="70" height="86" loading="lazy" decoding="async">'
          : '<span class="ch-photo-fallback" aria-hidden="true">' + esc(t.name.charAt(0)) + "</span>") +
          '<span class="ch-tag">' + side.toUpperCase() + "</span></div>" +
        "<h3>" + esc(t.name) + "</h3>" +
        '<p class="ch-meta">' + esc(t.electionTitle) + (t.party ? " · " + esc(t.party) : "") + " · " + esc(t.statusLabel) + "</p>" +
        termChips +
        (t.scoreStatus ? '<p class="ch-meta">이행 상태 · ' + esc(t.scoreStatus) + "</p>" : "") +
        '<div class="ch-big"><b>' + t.pct.toFixed(1) + '%</b><small>' + fmtScore(t.score) + "점 / 5 · 등급 " + esc(t.band.g) + "</small></div>" +
        '<span class="bar"><i style="width:' + t.pct.toFixed(1) + "%;background:" + color + '"></i></span>' +
        '<a class="ch-link" href="/scorecard?ce=' + encodeURIComponent(t.ce) + '">성적표 자세히 →</a>' +
        "</div>";
    };
    var heroes = $("cmpHeroes");
    if (heroes) heroes.innerHTML = hero(A, "a") + '<div class="cmp-vs"><span>VS</span></div>' + hero(B, "b");
    var legend = $("cmpLegend");
    if (legend) legend.innerHTML = '<span><i style="background:var(--series-a)"></i>A · ' + esc(A.name) + '</span><span><i style="background:var(--series-b)"></i>B · ' + esc(B.name) + "</span>";

    var evalRateA = A.target > 0 ? Math.round(A.evaluated / A.target * 100) : 0;
    var evalRateB = B.target > 0 ? Math.round(B.evaluated / B.target * 100) : 0;
    var rows = [
      { label: "종합 이행률", a: A.pct, b: B.pct, fa: A.pct.toFixed(1) + "%", fb: B.pct.toFixed(1) + "%", win: true },
      { label: "평균 점수", a: A.score, b: B.score, fa: fmtScore(A.score) + "점", fb: fmtScore(B.score) + "점", win: true },
      { label: "평가 항목", a: A.evaluated, b: B.evaluated, fa: fmtInt(A.evaluated) + " / " + fmtInt(A.target), fb: fmtInt(B.evaluated) + " / " + fmtInt(B.target), win: false },
      { label: "평가 완료율", a: evalRateA, b: evalRateB, fa: evalRateA + "%", fb: evalRateB + "%", win: false },
      { label: "공약 수", a: A.pledgeCount, b: B.pledgeCount, fa: fmtInt(A.pledgeCount) + "건", fb: fmtInt(B.pledgeCount) + "건", win: false },
      { label: "완료 공약 (평균 5.0)", a: A.buckets.done, b: B.buckets.done, fa: A.buckets.done + "건", fb: B.buckets.done + "건", win: true },
      { label: "임기 상태", a: null, b: null, fa: A.statusLabel, fb: B.statusLabel, win: false },
    ];
    if (A.scoreStatus || B.scoreStatus) rows.push({ label: "이행 상태", fa: A.scoreStatus || "—", fb: B.scoreStatus || "—", win: false });
    var table = $("cmpTable");
    if (table) {
      table.innerHTML = rows.map(function (r) {
        var aw = r.win && r.a != null && r.a > r.b;
        var bw = r.win && r.a != null && r.b > r.a;
        return '<div class="cmp-row">' +
          '<span class="cv a ' + (aw ? "win" : "") + '">' + (aw ? '<i class="wdot"></i>' : "") + esc(r.fa) + "</span>" +
          '<span class="cl">' + esc(r.label) + "</span>" +
          '<span class="cv b ' + (bw ? "win" : "") + '">' + esc(r.fb) + (bw ? '<i class="wdot"></i>' : "") + "</span>" +
          "</div>";
      }).join("");
    }

    // topic strengths
    var common = [];
    TOPIC_GROUPS.forEach(function (g) {
      var av = groupAvg(A, g), bv = groupAvg(B, g);
      if (av != null && bv != null) common.push({ label: g.label, a: av, b: bv });
    });
    common.sort(function (x, y) { return Math.max(y.a, y.b) - Math.max(x.a, x.b); });
    var hubChart = $("hubChart");
    var hubSummary = $("cmpHubSummary");
    var hubsBox = $("cmpHubs");
    if (!common.length) {
      if (hubsBox) hubsBox.hidden = true;
    } else {
      if (hubsBox) hubsBox.hidden = false;
      var aw = 0, bw = 0, tie = 0;
      if (hubChart) {
        hubChart.innerHTML = common.map(function (h) {
          var aWin = h.a > h.b, bWin = h.b > h.a;
          if (aWin) aw += 1; else if (bWin) bw += 1; else tie += 1;
          return '<div class="hc-row">' +
            '<span class="hc-val a num ' + (aWin ? "win" : "") + '">' + h.a.toFixed(1) + "</span>" +
            '<span class="hc-bar left"><i style="width:' + Math.min(100, h.a) + '%"></i></span>' +
            '<span class="hc-label">' + esc(h.label) + "</span>" +
            '<span class="hc-bar right"><i style="width:' + Math.min(100, h.b) + '%"></i></span>' +
            '<span class="hc-val b num ' + (bWin ? "win" : "") + '">' + h.b.toFixed(1) + "</span>" +
            "</div>";
        }).join("");
      }
      if (hubSummary) hubSummary.textContent = common.length + "개 분야 · " + A.name + " 우세 " + aw + " · " + B.name + " 우세 " + bw + (tie ? " · 동률 " + tie : "");
    }

    var caution = $("cmpCaution");
    if (caution) {
      caution.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5 2.8 19.5h18.4L12 3.5Z"/><path d="M12 10v4.5"/><circle cx="12" cy="17" r=".9" fill="currentColor" stroke="none"/></svg>' +
        "<span><b>비교 주의:</b> " + esc(A.name) + "은(는) <b>" + esc(A.statusLabel) + "</b>(공약 " + fmtInt(A.pledgeCount) + "건 · 세부 항목 " + fmtInt(A.evaluated) + "/" + fmtInt(A.target) + "개 평가), " +
        esc(B.name) + "은(는) <b>" + esc(B.statusLabel) + "</b>(공약 " + fmtInt(B.pledgeCount) + "건 · 세부 항목 " + fmtInt(B.evaluated) + "/" + fmtInt(B.target) + "개 평가). " +
        "평가 시점과 표본 수가 달라 단순 비교에 주의하세요.</span>";
    }
    loadSelectedEvaluationDates([A, B], updateCompareShare);
    updateCompareShare();
    try {
      var url = "/compare?a=" + encodeURIComponent(A.ce) + "&b=" + encodeURIComponent(B.ce);
      window.history.replaceState(null, "", url);
    } catch (_e) {}
  }

  function shareEvaluationDate(t) {
    if (t.latestEvaluationDate) return "최근 평가일 " + t.latestEvaluationDate;
    return t.dateState === "pending" ? "최근 평가일 확인 중…" : "최근 평가일 확인 불가";
  }

  function updateCompareShare() {
    var A = model.byCe[compareState.a], B = model.byCe[compareState.b];
    if (!A || !B) return;
    var pending = datesPending([A, B]);
    var quoteBtn = $("cmpQuoteBtn");
    if (quoteBtn) {
      quoteBtn.setAttribute("data-quote-text", compareSummaryText(A, B));
      quoteBtn.disabled = pending;
    }
    ["shareSave", "shareCopy"].forEach(function (id) {
      var btn = $(id);
      if (btn) btn.disabled = pending;
    });
    renderShare(A, B);
  }

  function renderShare(A, B) {
    var stage = $("shareStage");
    if (!stage) return;
    var imgA = safeImageUrl(A.image), imgB = safeImageUrl(B.image);
    stage.innerHTML = '<div class="share-card ' + compareState.shape + '">' +
      '<div class="sh-top"><span class="sh-brand">Candora</span><span class="sh-date">' + esc(today().replace(/-/g, ".")) + " 조회 · 공약 이행 리포트</span></div>" +
      '<div class="sh-title">' + esc(A.name) + " <em>vs</em> " + esc(B.name) + "</div>" +
      '<div class="sh-body">' +
        '<div class="sh-side" style="--sc:#7FB2FF">' + (imgA ? '<img src="' + esc(imgA) + '" alt="">' : '<span class="sh-initial" aria-hidden="true">' + esc(A.name.charAt(0)) + "</span>") +
          "<b>" + esc(A.name) + "</b><span>" + esc(A.electionTitle) + (A.party ? " · " + esc(A.party) : "") + "</span><span>" + esc(A.statusLabel) + " · 평가 " + fmtInt(A.evaluated) + "/" + fmtInt(A.target) + "개</span><span>" + esc(shareEvaluationDate(A)) + "</span>" + (A.scoreStatus ? "<span>이행 상태 · " + esc(A.scoreStatus) + "</span>" : "") + "<strong>" + A.pct.toFixed(1) + '%</strong><span class="bar"><i style="width:' + A.pct.toFixed(1) + '%;background:#7FB2FF"></i></span></div>' +
        '<div class="sh-vs">VS</div>' +
        '<div class="sh-side" style="--sc:#FFB07A">' + (imgB ? '<img src="' + esc(imgB) + '" alt="">' : '<span class="sh-initial" aria-hidden="true">' + esc(B.name.charAt(0)) + "</span>") +
          "<b>" + esc(B.name) + "</b><span>" + esc(B.electionTitle) + (B.party ? " · " + esc(B.party) : "") + "</span><span>" + esc(B.statusLabel) + " · 평가 " + fmtInt(B.evaluated) + "/" + fmtInt(B.target) + "개</span><span>" + esc(shareEvaluationDate(B)) + "</span>" + (B.scoreStatus ? "<span>이행 상태 · " + esc(B.scoreStatus) + "</span>" : "") + "<strong>" + B.pct.toFixed(1) + '%</strong><span class="bar"><i style="width:' + B.pct.toFixed(1) + '%;background:#FFB07A"></i></span></div>' +
      "</div>" +
      '<div class="sh-rows">' +
        '<div class="sh-row"><b class="a">' + fmtScore(A.score) + '점</b><span>평균 점수</span><b class="b">' + fmtScore(B.score) + "점</b></div>" +
        '<div class="sh-row"><b class="a">' + fmtInt(A.evaluated) + "/" + fmtInt(A.target) + '개</b><span>평가 항목</span><b class="b">' + fmtInt(B.evaluated) + "/" + fmtInt(B.target) + "개</b></div>" +
        '<div class="sh-row"><b class="a">' + fmtInt(A.pledgeCount) + '건</b><span>공약 수</span><b class="b">' + fmtInt(B.pledgeCount) + "건</b></div>" +
      "</div>" +
      '<div class="sh-foot"><b>candora.kr</b><span>조회일 ' + esc(today()) + "</span></div>" +
      "</div>";
    Array.prototype.forEach.call(document.querySelectorAll("#shapeSeg button"), function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-shape") === compareState.shape);
    });
  }

  function saveSharePng() {
    var A = model.byCe[compareState.a], B = model.byCe[compareState.b];
    if (!A || !B || datesPending([A, B])) return;
    var W = 1080, H = compareState.shape === "story" ? 1350 : 1080;
    var canvas = document.createElement("canvas");
    canvas.width = W; canvas.height = H;
    var ctx = canvas.getContext("2d");
    if (!ctx) { toast("이 브라우저에서는 이미지 저장을 지원하지 않습니다."); return; }
    var grad = ctx.createLinearGradient(0, 0, W, H);
    grad.addColorStop(0, "#0E2138"); grad.addColorStop(1, "#1A3556");
    ctx.fillStyle = grad; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#FFFFFF"; ctx.font = "900 54px 'Noto Serif KR', serif"; ctx.textBaseline = "top";
    ctx.fillText("Candora", 72, 66);
    ctx.fillStyle = "#9DB0C9"; ctx.font = "600 24px sans-serif"; ctx.textAlign = "right";
    ctx.fillText(today().replace(/-/g, ".") + " 조회 · 공약 이행 리포트", W - 72, 78);
    ctx.textAlign = "left"; ctx.fillStyle = "#FFFFFF"; ctx.font = "800 52px sans-serif";
    ctx.fillText(A.name + "  vs  " + B.name, 72, 170);
    ctx.font = "600 24px sans-serif"; ctx.fillStyle = "#9DB0C9";
    ctx.fillText("법률소비자연맹 0~5점 기준 · 임기 중/종료 임기 표본 주의", 72, 244);

    var colW = (W - 144 - 80) / 2;
    function drawSide(t, x, color) {
      ctx.fillStyle = color; ctx.font = "800 30px sans-serif"; ctx.fillText(t.electionTitle, x, 308, colW);
      ctx.fillText(t.statusLabel + (t.scoreStatus ? " · 이행 상태 " + t.scoreStatus : ""), x, 346, colW);
      ctx.fillStyle = "#FFFFFF"; ctx.font = "900 76px sans-serif"; ctx.fillText(t.name, x, 382, colW);
      ctx.fillStyle = color; ctx.font = "900 120px sans-serif"; ctx.fillText(t.pct.toFixed(1) + "%", x, 465, colW);
      ctx.fillStyle = "#DCE5F0"; ctx.font = "700 34px sans-serif";
      ctx.fillText(fmtScore(t.score) + "점 / 5 · 등급 " + t.band.g, x, 590, colW);
      ctx.fillStyle = "#9DB0C9"; ctx.font = "500 26px sans-serif";
      ctx.fillText("공약 " + fmtInt(t.pledgeCount) + "건", x, 637, colW);
      ctx.fillText("평가 " + fmtInt(t.evaluated) + "/" + fmtInt(t.target) + "개 항목", x, 669, colW);
      ctx.fillText(shareEvaluationDate(t), x, 701, colW);
      ctx.fillStyle = "rgba(255,255,255,.14)"; ctx.fillRect(x, 738, colW, 14);
      ctx.fillStyle = color; ctx.fillRect(x, 738, Math.max(0, colW * t.pct / 100), 14);
    }
    drawSide(A, 72, "#7FB2FF");
    drawSide(B, 72 + colW + 80, "#FFB07A");
    ctx.fillStyle = "#9DB0C9"; ctx.font = "700 40px serif"; ctx.textAlign = "center";
    ctx.fillText("VS", W / 2, 510); ctx.textAlign = "left";

    var rows = [
      ["평균 점수", fmtScore(A.score) + "점", fmtScore(B.score) + "점"],
      ["평가 항목", fmtInt(A.evaluated) + " / " + fmtInt(A.target), fmtInt(B.evaluated) + " / " + fmtInt(B.target)],
      ["공약 수", fmtInt(A.pledgeCount) + "건", fmtInt(B.pledgeCount) + "건"],
      ["임기 상태", A.statusLabel, B.statusLabel],
    ];
    var y = 754;
    var rowStep = compareState.shape === "story" ? 95 : 45;
    rows.forEach(function (r) {
      y += rowStep;
      ctx.fillStyle = "#DCE5F0"; ctx.font = "700 34px sans-serif"; ctx.fillText(r[1], 72, y);
      ctx.fillStyle = "#9DB0C9"; ctx.font = "600 28px sans-serif"; ctx.textAlign = "center"; ctx.fillText(r[0], W / 2, y + 2);
      ctx.fillStyle = "#F0C8A8"; ctx.font = "700 34px sans-serif"; ctx.textAlign = "right"; ctx.fillText(r[2], W - 72, y + 2);
      ctx.textAlign = "left";
    });
    ctx.strokeStyle = "rgba(255,255,255,.14)"; ctx.beginPath(); ctx.moveTo(72, H - 110); ctx.lineTo(W - 72, H - 110); ctx.stroke();
    ctx.fillStyle = "#DCE5F0"; ctx.font = "700 28px sans-serif"; ctx.fillText("candora.kr", 72, H - 82);
    ctx.fillStyle = "#8CA0B9"; ctx.font = "500 24px sans-serif"; ctx.textAlign = "right";
    ctx.fillText("조회일 " + today() + "", W - 72, H - 82);

    try {
      var link = document.createElement("a");
      link.download = "candora-compare-" + A.name + "-vs-" + B.name + ".png";
      link.href = canvas.toDataURL("image/png");
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      toast("공유 카드 PNG를 저장했어요.");
    } catch (_e) {
      toast("이미지 저장에 실패했어요. 미리보기 카드를 길게 눌러 저장해 주세요.");
    }
  }

  function personKeyOfCe(ce) {
    var p = model.personByTermCe[ce];
    return p ? p.key : "";
  }

  function otherPersonPrimaryCe(key) {
    var other = (model.persons || []).filter(function (p) { return p.key !== key; })[0];
    return other ? other.primary.ce : "";
  }

  function bindCompare() {
    var a = $("cmpA"), b = $("cmpB");
    if (a) a.addEventListener("change", function () {
      compareState.a = a.value;
      if (personKeyOfCe(compareState.a) === personKeyOfCe(compareState.b)) {
        var altB = otherPersonPrimaryCe(personKeyOfCe(compareState.a));
        if (altB) compareState.b = altB;
      }
      renderCompare();
    });
    if (b) b.addEventListener("change", function () {
      compareState.b = b.value;
      if (personKeyOfCe(compareState.a) === personKeyOfCe(compareState.b)) {
        var altA = otherPersonPrimaryCe(personKeyOfCe(compareState.b));
        if (altA) compareState.a = altA;
      }
      renderCompare();
    });
    // v3.2 맞비교 카드 [제N대] 임기 전환 칩 — 그 임기의 점수·공약·표본·인용 문구가 즉시 전환된다.
    var heroes = $("cmpHeroes");
    if (heroes) heroes.addEventListener("click", function (ev) {
      var chip = ev.target && ev.target.closest ? ev.target.closest("[data-cmp-term]") : null;
      if (!chip) return;
      var parts = String(chip.getAttribute("data-cmp-term") || "").split(":");
      var side = parts[0], ce = parts[1];
      if (!model.byCe[ce]) return;
      if (side === "a") compareState.a = ce;
      else if (side === "b") compareState.b = ce;
      else return;
      if (compareState.a === compareState.b) return;
      renderCompare();
    });
    var swap = $("cmpSwap");
    if (swap) swap.addEventListener("click", function () {
      var tmp = compareState.a; compareState.a = compareState.b; compareState.b = tmp;
      renderCompare();
    });
    Array.prototype.forEach.call(document.querySelectorAll("#shapeSeg button"), function (btn) {
      btn.addEventListener("click", function () {
        compareState.shape = btn.getAttribute("data-shape") === "story" ? "story" : "square";
        renderShare(model.byCe[compareState.a], model.byCe[compareState.b]);
      });
    });
    var save = $("shareSave");
    if (save) save.addEventListener("click", saveSharePng);
    var copy = $("shareCopy");
    if (copy) copy.addEventListener("click", function () {
      var A = model.byCe[compareState.a], B = model.byCe[compareState.b];
      if (!A || !B || datesPending([A, B])) return;
      var text = compareSummaryText(A, B);
      var util = window.CandoraV3 || {};
      var done = function (ok) { toast(ok ? "요약 문구를 복사했어요." : "복사에 실패했어요."); };
      if (util.copyText) util.copyText(text).then(done); else done(false);
    });
  }

  function switchTerm(ce) {
    var term = model.byCe[ce];
    if (!term) return;
    try { window.history.replaceState(null, "", "/scorecard?ce=" + encodeURIComponent(term.ce)); } catch (_e) {}
    renderScorecard(term);
  }

  function bindScorecard() {
    var strip = $("personStrip");
    if (strip) {
      strip.addEventListener("click", function (ev) {
        var btn = ev.target && ev.target.closest ? ev.target.closest("[data-ce]") : null;
        if (!btn) return;
        switchTerm(btn.getAttribute("data-ce"));
      });
    }
    // v3.2 상세 성적표 맨 위 [제N대] 임기 전환 칩
    var termbar = $("scTermbar");
    if (termbar) {
      termbar.addEventListener("click", function (ev) {
        var chip = ev.target && ev.target.closest ? ev.target.closest("[data-term-switch]") : null;
        if (!chip) return;
        switchTerm(chip.getAttribute("data-term-switch"));
      });
    }
  }

  function init() {
    var isScorecard = Boolean($("scorecardRoot"));
    var isCompare = Boolean($("compareRoot"));
    if (!isScorecard && !isCompare) return;
    Promise.all([
      window.CandoraOverview.fetchAll("대통령"),
      apiGet("/api/promises?fields=compact"),
    ]).then(function (parts) {
      buildModel(parts[0], parts[1]);
      if (!model.terms.length) {
        var msg = $("compareMessage");
        if (msg) msg.textContent = "아직 평가가 완료된 대통령 당선 임기가 없습니다.";
        if (isScorecard) {
          var nameEl = $("scName");
          if (nameEl) nameEl.textContent = "평가 준비 중";
          var metaEl = $("scMeta");
          if (metaEl) metaEl.textContent = "아직 평가가 완료된 대통령 당선 임기가 없습니다.";
        }
        return;
      }
      if (isScorecard) {
        bindScorecard();
        renderScorecard(currentTermFromUrl());
      }
      if (isCompare) {
        bindCompare();
        compareParams();
        renderCompare();
      }
    }).catch(function () {
      var msg = $("compareMessage");
      if (msg) msg.textContent = "데이터를 불러오지 못했습니다. 잠시 후 새로고침해 주세요.";
      var nameEl = $("scName");
      if (nameEl) nameEl.textContent = "불러오기 실패";
      var metaEl = $("scMeta");
      if (metaEl) metaEl.textContent = "공약 이행 데이터를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.";
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
