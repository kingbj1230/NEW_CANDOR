// Candora home — v3 editorial redesign (2026-12-29).
//
// Every number comes from the existing public APIs; nothing is hard-coded:
//   /api/progress-overview  · /api/politicians · /api/promises?fields=compact
//   /api/recent-evaluations?limit=12
// Performance: progress-overview can be slow on a server cache miss, so the
// home paints from the same sessionStorage caches the list pages use (shared
// keys) and refreshes in the background when the cache is stale.
//
// 국회의원 tab: renders only the members the public API returned
// (election_title contains 국회의원). While the API returns none, the tab shows
// an empty 17 시·도 map with a neutral "차례로 공개" note and no fabricated numbers.
(function () {
  "use strict";

  var FRESH_MS = 90 * 1000;
  var STALE_MS = 10 * 60 * 1000;
  var CHART_LIMIT = 8;

  var SOURCES = {
    progress: { overviewScope: "대통령" },
    assemblyProgress: { overviewScope: "국회의원" },
    politicians: {
      api: "/api/politicians",
      cacheKey: "politician_list_cache_v20261222",
      pick: function (payload) {
        return { politicians: Array.isArray(payload?.politicians) ? payload.politicians : [] };
      },
    },
    promises: {
      api: "/api/promises?fields=compact",
      cacheKey: "promise_cards_cache_v20261222",
      pick: function (payload) {
        return {
          candidates: Array.isArray(payload?.candidates) ? payload.candidates : [],
          promises: Array.isArray(payload?.promises) ? payload.promises : [],
          total: payload?.total,
        };
      },
    },
  };

  // Topic groups are a UI mapping over the existing (overlapping) field
  // categories; keep in sync with PROMISE_TOPIC_GROUPS in browse.js so the
  // home count and the list filter use the same predicate.
  var TOPIC_GROUPS = [
    { label: "경제 · 재정", search: "경제", keywords: ["재정", "경제"] },
    { label: "복지 · 보건", search: "복지", keywords: ["복지", "보건"] },
    { label: "교육", search: "교육", keywords: ["교육"] },
    { label: "국방 · 외교 · 통일", search: "국방", keywords: ["국방", "통일", "외교"] },
    { label: "정치 · 행정 · 사법", search: "정치", keywords: ["정치", "행정", "사법"] },
    { label: "산업 · 과학기술", search: "산업", keywords: ["산업", "과학", "정보통신"] },
    { label: "노동", search: "노동", keywords: ["노동"] },
    { label: "건설 · 교통 · 주거", search: "주거", keywords: ["건설", "교통", "주거"] },
    { label: "환경 · 기후", search: "환경", keywords: ["환경", "기후"] },
    { label: "농림 · 수산", search: "농림", keywords: ["농림", "수산", "농민"] },
  ];

  // Grade bands (same thresholds as /methodology#grades).
  var GRADE_NOTE = "등급 기준(이행률 = 평균점수÷5×100): A+ 80% 이상 · A 70~79.9% · B+ 60~69.9% · B 50~59.9% · C 40~49.9% · D 40% 미만";

  var REGION_META = [
    ["서울", "11", "서울특별시"], ["경기", "41", "경기도"], ["인천", "28", "인천광역시"],
    ["부산", "26", "부산광역시"], ["대구", "27", "대구광역시"], ["광주", "GJ", "광주광역시"],
    ["대전", "30", "대전광역시"], ["울산", "31", "울산광역시"], ["세종", "36", "세종특별자치시"],
    ["강원", "51", "강원특별자치도"], ["충북", "43", "충청북도"], ["충남", "44", "충청남도"],
    ["전북", "52", "전북특별자치도"], ["전남", "JN", "전라남도"], ["경북", "47", "경상북도"],
    ["경남", "48", "경상남도"], ["제주", "50", "제주특별자치도"],
  ];
  var REGION_MATCH = {
    "서울": ["서울"], "경기": ["경기"], "인천": ["인천"], "부산": ["부산"], "대구": ["대구"],
    "광주": ["광주"], "대전": ["대전"], "울산": ["울산"], "세종": ["세종"], "강원": ["강원"],
    "충북": ["충북", "충청북"], "충남": ["충남", "충청남"], "전북": ["전북", "전라북"],
    "전남": ["전남", "전라남"], "경북": ["경북", "경상북"], "경남": ["경남", "경상남"], "제주": ["제주"],
  };
  var MAP_ORDER = ["41", "51", "43", "44", "47", "52", "JN", "48", "50", "28", "11", "26", "27", "GJ", "30", "31", "36"];
  var LABEL_BOTH = ["41", "51", "43", "44", "52", "JN", "47", "48", "50"];
  var LABEL_NAME = ["11", "26", "27", "28", "GJ", "30", "31", "36"];
  var LABEL_OVERRIDE = { "28": [1, 0], "36": [-2, -8], "30": [-1, 3], "26": [-14, 8], "27": [-1, -20] };
  var LABEL_VERTICAL = { "28": true };
  var RAMP = [[0.0, "#E6EEFC"], [0.35, "#A9C2F3"], [0.58, "#5A85DD"], [0.78, "#224C9E"], [1.0, "#0F2440"]];
  var INK = "#0F1C2E";
  var PARTY_COLORS = {
    "더불어민주당": "#1F5BB5", "더불어민주연합": "#1F5BB5", "국민의힘": "#C93B3B", "국민미래": "#C93B3B",
    "국민의미래": "#C93B3B", "개혁신당": "#C96A1F", "기본소득당": "#6D4AC4", "조국혁신당": "#6B3FA0",
    "진보당": "#B03A3A", "새로운미래": "#2E8B9A", "무소속": "#8E99A8",
  };

  var state = {
    progress: null,
    assemblyProgress: null,
    assemblyLoading: false,
    assemblyError: false,
    politicians: null,
    promises: null,
    recent: null,
    recentFetchedAt: 0,
    tab: "pres",
    chartSort: "score",
    chartAll: false,
    region: "all",
    asmParty: "all",
    asmQuery: "",
    asmLimit: 12,
    evalItems: [],
  };

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatScore(value) {
    var num = Number(value);
    if (!Number.isFinite(num)) return "-";
    return String(parseFloat(num.toFixed(2)));
  }

  function formatInt(value) {
    var num = Number(value);
    if (!Number.isFinite(num)) return "0";
    return Math.round(num).toLocaleString("ko-KR");
  }

  function pad2(n) {
    return (n < 10 ? "0" : "") + n;
  }

  function fmtDot(iso) {
    var text = String(iso || "").trim();
    if (!text) return "";
    var m = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!m) return text.slice(0, 10);
    return m[1] + "." + m[2] + "." + m[3];
  }

  function v3() { return window.CandoraV3 || {}; }

  function safeImageUrl(value) {
    var url = String(value || "").trim();
    if (/^https?:\/\//i.test(url)) return url;
    if (url.charAt(0) === "/" && url.charAt(1) !== "/") return url;
    return "";
  }

  // Politician photo thumbnail, tone-unified in CSS (near-grayscale).
  // No photo -> initial placeholder, never a broken image.
  function avatarMarkup(row, extraClass, size) {
    var name = String(row?.candidate_name || "정치인");
    var url = safeImageUrl(row?.candidate_image);
    if (url) {
      return '<img class="home-avatar ' + extraClass + '" src="' + escapeHtml(url) +
        '" alt="' + escapeHtml(name) + '" width="' + size + '" height="' + size +
        '" loading="lazy" decoding="async">';
    }
    return '<span class="home-avatar home-avatar-empty ' + extraClass +
      '" aria-hidden="true">' + escapeHtml(name.charAt(0) || "?") + "</span>";
  }

  function pctOfScore(score) {
    var num = Number(score);
    if (!Number.isFinite(num)) return 0;
    return Math.max(0, Math.min(100, (num / 5) * 100));
  }

  function band(pct) {
    if (pct >= 80) return { g: "A+", c: "#0B7A54", bg: "#E1F2E9", label: "탁월" };
    if (pct >= 70) return { g: "A", c: "#0F8A5F", bg: "#E6F4EC", label: "우수" };
    if (pct >= 60) return { g: "B+", c: "#2463D4", bg: "#E9F0FD", label: "양호" };
    if (pct >= 50) return { g: "B", c: "#B2720B", bg: "#FAF0DA", label: "보통" };
    if (pct >= 40) return { g: "C", c: "#C05A2E", bg: "#F9EDE5", label: "미흡" };
    return { g: "D", c: "#BC3B2E", bg: "#F9E8E5", label: "부족" };
  }

  var SCORE_LEVELS = [
    { min: 5, label: "완료", c: "#0F8A5F", bg: "#E6F4EC" },
    { min: 4, label: "대부분 이행", c: "#3E8E5A", bg: "#EAF4ED" },
    { min: 3, label: "절반 이행", c: "#2463D4", bg: "#E9F0FD" },
    { min: 2, label: "일부 이행", c: "#B2720B", bg: "#FAF0DA" },
    { min: 1, label: "착수", c: "#C05A2E", bg: "#F9EDE5" },
    { min: 0, label: "미이행", c: "#BC3B2E", bg: "#F9E8E5" },
  ];

  function scoreMeta(score) {
    var v = (score == null || isNaN(Number(score))) ? 0 : Number(score);
    return SCORE_LEVELS.find(function (l) { return v >= l.min; }) || SCORE_LEVELS[SCORE_LEVELS.length - 1];
  }

  function scoreBarMarkup(score, evaluated) {
    if (!evaluated || score == null || !Number.isFinite(Number(score))) return "";
    var width = Math.max(0, Math.min(100, (Number(score) / 5) * 100));
    return '<span class="rank-bar" aria-hidden="true"><i style="width:' + width.toFixed(1) + '%;background:var(--accent)"></i></span>';
  }

  function readCache(source) {
    try {
      var raw = sessionStorage.getItem(source.cacheKey);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      var savedAt = Number(parsed?.savedAt || 0);
      var age = Date.now() - savedAt;
      if (!savedAt || age < 0 || age > STALE_MS) return null;
      return { data: parsed, isFresh: age <= FRESH_MS };
    } catch (_err) {
      return null;
    }
  }

  function writeCache(source, data) {
    try {
      var row = Object.assign({}, data, { savedAt: Date.now() });
      sessionStorage.setItem(source.cacheKey, JSON.stringify(row));
    } catch (_err) {
      // Ignore cache write failures (quota/private mode).
    }
  }

  function loadSource(name, onData) {
    var source = SOURCES[name];
    if (source.overviewScope) {
      var overviewCache = window.CandoraOverview.read(source.overviewScope);
      if (overviewCache) {
        onData(overviewCache);
        if (overviewCache.isFresh) return;
      }
      window.CandoraOverview.fetchAll(source.overviewScope)
        .then(onData).catch(function () { if (!overviewCache) onData(null); });
      return;
    }
    var cached = readCache(source);
    if (cached) {
      onData(cached.data);
      if (cached.isFresh) return;
    }
    fetch(source.api, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (resp) {
        if (!resp.ok) throw new Error("home api failed");
        return resp.json();
      })
      .then(function (payload) {
        if (payload?.warning && cached) return; // keep the fuller cached copy
        var data = source.pick(payload);
        writeCache(source, data);
        onData(data);
      })
      .catch(function () {
        if (!cached) onData(null);
      });
  }

  function setMetric(name, mainHtml, unitText) {
    var el = document.querySelector('[data-metric="' + name + '"]');
    if (!el) return;
    el.innerHTML = '<b class="num">' + mainHtml + "</b>" + (unitText ? "<small>" + unitText + "</small>" : "");
  }

  function setMetricSub(name, text) {
    var el = document.querySelector('[data-metric-sub="' + name + '"]');
    if (el) el.textContent = text;
  }

  function isAssemblyType(electionType) {
    var type = String(electionType || "");
    return type.indexOf("국회") !== -1 || type.indexOf("총선") !== -1;
  }

  function isWinnerRow(row) {
    return String(row?.result || "") === "당선";
  }

  function isEvaluatedRow(row) {
    return Number(row?.evaluated_count || 0) > 0 && row?.avg_progress != null;
  }

  /* ---------------- data aggregation ---------------- */

  function presidentRows() {
    var rows = Array.isArray(state.progress?.rows) ? state.progress.rows : [];
    return rows.filter(function (row) { return !isAssemblyType(row?.election_type); });
  }

  function winnerTerms() {
    return presidentRows().filter(isWinnerRow);
  }

  function evaluatedWinnerTerms() {
    return winnerTerms().filter(isEvaluatedRow);
  }

  function latestWinnerTerm() {
    return winnerTerms().slice().sort(function (a, b) {
      return String(b.election_date || "").localeCompare(String(a.election_date || ""));
    })[0] || null;
  }

  /* ---------------- 인물(정치인) 묶기 — v3.2 ----------------
     임기별 카드 중복 제거: 평가 점수가 등록된 당선 임기를 인물별로 묶음.
     한 사람이 여러 임기를 가진 경우(박정희 제5~7대, 이승만 제2~3대)는
     카드·랭킹·검색에서 인물 1건으로만 보여주고, 성적표·맞비교의
     [제N대] 임기 전환 칩으로 임기를 바꾼다.
     - 대표(기본) 임기: 평가 점수가 있는 임기 중 가장 최신(대선일 기준)
     - range / rangeShort: 보유 임기 범위 라벨 (예: 제5~7대 / 5~7대) */
  function personKeyOf(row) {
    return String(row?.candidate_id || row?.candidate_name || "");
  }

  function electionNoOf(title) {
    var m = String(title || "").match(/제\s*(\d+)\s*대/);
    return m ? parseInt(m[1], 10) : NaN;
  }

  function groupPersons(rows) {
    var byPerson = {};
    var list = [];
    (rows || []).forEach(function (row) {
      var key = personKeyOf(row);
      if (!key) return;
      var p = byPerson[key];
      if (!p) {
        p = { key: key, name: row.candidate_name, party: row.party || "", candidateId: row.candidate_id || "", terms: [] };
        byPerson[key] = p;
        list.push(p);
      }
      p.terms.push(row);
    });
    list.forEach(function (p) {
      p.terms.sort(function (a, b) {
        return String(a.election_date || "").localeCompare(String(b.election_date || ""));
      });
      p.primary = p.terms[p.terms.length - 1]; // 대선일 오름차순의 마지막 = 가장 최신 임기
      p.multi = p.terms.length > 1;
      var nos = p.terms.map(function (r) { return electionNoOf(r.election_title); }).filter(function (n) { return Number.isFinite(n); });
      var contiguous = nos.length > 1 && nos.every(function (n, i) { return i === 0 || n === nos[i - 1] + 1; });
      p.range = nos.length
        ? (nos.length > 1
          ? (contiguous ? "제" + nos[0] + "~" + nos[nos.length - 1] + "대" : nos.map(function (n) { return "제" + n + "대"; }).join("·"))
          : "제" + nos[0] + "대")
        : String(p.primary.election_title || "");
      p.rangeShort = nos.length
        ? (nos.length > 1
          ? (contiguous ? nos[0] + "~" + nos[nos.length - 1] + "대" : nos.join("·") + "대")
          : nos[0] + "대")
        : "";
    });
    return list;
  }

  function evaluatedPersons() {
    return groupPersons(evaluatedWinnerTerms());
  }

  function pledgesByCe() {
    var map = {};
    var rows = Array.isArray(state.promises?.promises) ? state.promises.promises : [];
    rows.forEach(function (p) {
      var key = String(p?.candidate_election_id || "");
      if (!key) return;
      if (!map[key]) map[key] = [];
      map[key].push(p);
    });
    return map;
  }

  function termDisplayLabel(row) {
    var state = window.CandoraTermStatus ? window.CandoraTermStatus.termState(row?.term_end) : "unknown";
    return state === "ended" ? "종료 임기" : state === "ongoing" ? "임기 중" : "임기 확인 불가";
  }

  function endedStatus(row, score, evaluated) {
    return window.CandoraTermStatus ? window.CandoraTermStatus.endedScoreLabel(score, evaluated, row?.term_end) : "";
  }

  function termStats(row, byCe) {
    var ce = String(row?.candidate_election_id || "");
    var list = byCe[ce] || [];
    var target = 0;
    var evaluated = 0;
    list.forEach(function (p) {
      target += Number(p?.target_count || 0);
      evaluated += Number(p?.evaluated_count || 0);
    });
    var score = Number(row?.avg_progress);
    var pct = pctOfScore(score);
    return {
      pledgeCount: list.length,
      target: target || Number(row?.target_count || 0),
      evaluated: evaluated || Number(row?.evaluated_count || 0),
      score: score,
      pct: Math.round(pct * 10) / 10,
      band: band(pct),
    };
  }

  /* ---------------- stat strip ---------------- */

  function renderMetrics() {
    var politicians = Array.isArray(state.politicians?.politicians) ? state.politicians.politicians : null;
    var promises = Array.isArray(state.promises?.promises) ? state.promises.promises : null;
    var rows = Array.isArray(state.progress?.rows) ? state.progress.rows : null;

    if (politicians) setMetric("politicians", formatInt(politicians.length), "명");
    if (promises) setMetric("promises", formatInt(promises.length), "건");
    if (rows) {
      // 첫 화면 통계 바는 역대 대선(대통령) 기준만 센다 — 국회의원 데이터가 공개돼도 섞이지 않게.
      var presidentRows = rows.filter(function (row) { return !isAssemblyType(row?.election_type); });
      var elections = {};
      presidentRows.forEach(function (row) {
        var id = String(row?.election_id || "");
        if (id) elections[id] = true;
      });
      setMetric("elections", formatInt(Object.keys(elections).length), "회");
      // 이행 평가는 당선인 공약 항목을 대상으로 하므로 분모도 당선 행만 합산한다
      // (낙선·사퇴 후보의 미평가 항목까지 섞이면 진행률이 실제보다 낮아 보인다).
      var evaluatedRows = presidentRows.filter(isWinnerRow);
      var metricRows = evaluatedRows;
      var evaluatedSum = metricRows.reduce(function (sum, row) { return sum + Number(row?.evaluated_count || 0); }, 0);
      var targetSum = metricRows.reduce(function (sum, row) { return sum + Number(row?.target_count || 0); }, 0);
      // 평가가 시작된(evaluated_count>0, 점수 있음) 당선 임기 → 인물 1명당 1건으로 묶어 센다.
      // 평가 결과가 있는 임기 및 당선인만 집계하며, 전체 당선인 수와 구분한다.
      var completedTermRows = evaluatedRows.filter(isEvaluatedRow);
      var personKeys = {};
      completedTermRows.forEach(function (row) {
        var key = personKeyOf(row);
        if (key) personKeys[key] = true;
      });
      var completionRate = targetSum > 0 ? Math.round((evaluatedSum / targetSum) * 100) : 0;
      setMetric("persons", formatInt(Object.keys(personKeys).length), "명");
      setMetricSub("terms", formatInt(completedTermRows.length));
      if (targetSum > 0) setMetric("evaluated", formatInt(completionRate), "%");
      else setMetric("evaluated", "—", "");
      setMetricSub("target", formatInt(targetSum));
      setMetricSub("evaluatedRatio", formatInt(evaluatedSum) + " / " + formatInt(targetSum));
    }
  }

  /* ---------------- 대표 성적표 (horizontal scroll + hint) ---------------- */

  function heroImageMarkup(row, cls) {
    var name = String(row?.candidate_name || "정치인");
    var url = safeImageUrl(row?.candidate_image);
    if (url) {
      return '<img class="' + cls + '" src="' + escapeHtml(url) + '" alt="' + escapeHtml(name) +
        '" width="58" height="72" loading="lazy" decoding="async">';
    }
    return '<span class="' + cls + ' pcard-photo-empty" aria-hidden="true">' + escapeHtml(name.charAt(0) || "?") + "</span>";
  }

  function featuredPersons() {
    // 인물 1명당 카드 1장 — 대표(기본) 임기 기준. 현 대통령 인물을 먼저, 나머지는 대표 임기 점수순.
    var persons = evaluatedPersons().slice().sort(function (a, b) {
      return Number(b.primary.avg_progress) - Number(a.primary.avg_progress);
    });
    var current = latestWinnerTerm();
    var currentKey = current ? personKeyOf(current) : "";
    var picked = [];
    var seen = {};
    function push(p) {
      if (!p || seen[p.key]) return;
      seen[p.key] = true;
      picked.push(p);
    }
    persons.forEach(function (p) { if (p.key === currentKey) push(p); });
    persons.forEach(push);
    return picked.slice(0, 4);
  }

  function renderFeatured() {
    var grid = document.getElementById("featuredGrid");
    if (!grid) return;
    var byCe = pledgesByCe();
    var current = latestWinnerTerm();
    var list = featuredPersons();
    if (!list.length) {
      grid.innerHTML = '<p class="empty-note">아직 평가 점수가 등록된 대통령 임기가 없습니다.</p>';
      updateScrollHint();
      return;
    }
    grid.innerHTML = list.map(function (person) {
      var row = person.primary;
      var st = termStats(row, byCe);
      var isCurrent = current && String(current.candidate_election_id) === String(row.candidate_election_id) && termDisplayLabel(row) === "임기 중";
      var href = "/scorecard?ce=" + encodeURIComponent(String(row.candidate_election_id || ""));
      return '<a class="pcard" href="' + href + '" aria-label="' + escapeHtml(person.name) + " " + escapeHtml(person.range) + ' 한 장 성적표 보기">' +
        '<span class="pcard-top">' +
          '<span class="pcard-photo-wrap">' + heroImageMarkup(row, "pcard-photo") +
            (isCurrent ? '<span class="pcard-badge">현 대통령</span>' : "") +
          "</span>" +
          '<span class="pcard-info">' +
            '<span class="pcard-name">' + escapeHtml(row.candidate_name) + "</span>" +
            '<span class="pcard-meta">' + escapeHtml(person.range) + (row.party ? " · " + escapeHtml(row.party) : "") + "</span>" +
            '<span class="pcard-meta">' + termDisplayLabel(row) + " · 공약 " + formatInt(st.pledgeCount) + "건 · <span class=\"pcard-meta-keep\">세부 항목 " + formatInt(st.evaluated) + "개</span></span>" +
          "</span>" +
          '<span class="pcard-grade grade" style="--c:' + st.band.c + ";--cbg:" + st.band.bg + '" title="' + escapeHtml(GRADE_NOTE) + '">' + st.band.g + "</span>" +
        "</span>" +
        '<span class="pcard-score"><span class="pcard-pct" style="color:' + st.band.c + '">' + st.pct.toFixed(1) + '%</span>' +
          '<span class="pcard-pt">' + formatScore(st.score) + "점 / 5</span></span>" +
        '<span class="bar"><i style="width:' + st.pct.toFixed(1) + '%;background:' + st.band.c + '"></i></span>' +
        '<span class="pcard-foot"><span>' + (endedStatus(row, st.score, true) ? escapeHtml(endedStatus(row, st.score, true)) + " · " : "") + '공약 ' + formatInt(st.pledgeCount) + "건 · 항목 " + formatInt(st.evaluated) + "/" + formatInt(st.target) + "</span>" +
          '<span class="pcard-arrow" aria-hidden="true">→</span></span>' +
        "</a>";
    }).join("");
    updateScrollHint();
  }

  function setupScrollHint() {
    var wrap = document.getElementById("featuredScroll");
    var scroller = document.getElementById("featuredGrid");
    var dots = document.getElementById("featuredDots");
    if (!wrap || !scroller) return;
    function update() {
      var can = scroller.scrollWidth > scroller.clientWidth + 4;
      wrap.classList.toggle("can-scroll", can);
      if (dots) {
        var cards = scroller.querySelectorAll(".pcard");
        if (dots.children.length !== cards.length) {
          dots.innerHTML = cards.length
            ? Array.prototype.map.call(cards, function () { return "<i></i>"; }).join("")
            : "";
        }
        var max = scroller.scrollWidth - scroller.clientWidth;
        var ratio = max > 0 ? Math.max(0, Math.min(1, scroller.scrollLeft / max)) : 0;
        var activeIndex = Math.round(ratio * Math.max(0, cards.length - 1));
        Array.prototype.forEach.call(dots.children, function (dot, i) {
          dot.classList.toggle("on", i === activeIndex);
        });
        dots.hidden = cards.length < 2;
      }
    }
    if (scroller.getAttribute("data-hint-bound") !== "1") {
      scroller.setAttribute("data-hint-bound", "1");
      scroller.addEventListener("scroll", update, { passive: true });
      window.addEventListener("resize", update);
    }
    update();
  }

  function updateScrollHint() {
    setupScrollHint();
  }

  /* ---------------- 한눈에 보는 역대 이행률 ---------------- */

  function renderChart() {
    var card = document.getElementById("chartCard");
    var sortBox = document.getElementById("chartSort");
    if (!card) return;
    if (sortBox) {
      sortBox.innerHTML = '<div class="seg v3-small">' +
        '<button type="button" data-chart-sort="score" class="' + (state.chartSort === "score" ? "active" : "") + '">점수순</button>' +
        '<button type="button" data-chart-sort="era" class="' + (state.chartSort === "era" ? "active" : "") + '">대수순</button>' +
        "</div>";
    }
    var list = evaluatedPersons();
    if (state.chartSort === "score") {
      list.sort(function (a, b) { return Number(b.primary.avg_progress) - Number(a.primary.avg_progress); });
    } else {
      list.sort(function (a, b) {
        return String(b.primary.election_date || "").localeCompare(String(a.primary.election_date || ""));
      });
    }
    if (!list.length) {
      card.innerHTML = '<p class="empty-note">아직 평가 점수가 등록된 대통령 당선 임기가 없습니다. 평가가 진행되면 이곳에 순위가 표시됩니다.</p>';
      return;
    }
    var current = latestWinnerTerm();
    var byCe = pledgesByCe();
    var show = state.chartAll ? list : list.slice(0, CHART_LIMIT);
    var rows = show.map(function (person, i) {
      var row = person.primary;
      var st = termStats(row, byCe);
      var isCurrent = current && String(current.candidate_election_id) === String(row.candidate_election_id);
      var href = "/scorecard?ce=" + encodeURIComponent(String(row.candidate_election_id || ""));
      return '<a class="rank-row" href="' + href + '" aria-label="' + escapeHtml(person.name) + " " + escapeHtml(person.range) + ' 성적표 보기">' +
        '<span class="rank-no num">' + pad2(i + 1) + "</span>" +
        avatarMarkup(row, "home-avatar-rank rank-photo", 30) +
        '<span class="rank-mid">' +
          '<span class="rank-top"><b>' + escapeHtml(row.candidate_name) + "</b>" +
            '<span class="rank-meta">' + escapeHtml(person.range) + (row.party ? " · " + escapeHtml(row.party) : "") + "</span></span>" +
          scoreBarMarkup(st.score, true) +
          '<span class="rank-sample">' + termDisplayLabel(row) + " · 공약 " + formatInt(st.pledgeCount) + "건 · 세부 항목 " + formatInt(st.evaluated) + "/" + formatInt(st.target) + "개" + (endedStatus(row, st.score, true) ? " · " + escapeHtml(endedStatus(row, st.score, true)) : "") + "</span>" +
        "</span>" +
        '<span class="rank-val"><b>' + st.pct.toFixed(1) + "%</b><small>" + formatScore(st.score) + "점 " +
          '<span class="grade" style="--c:' + st.band.c + ";--cbg:" + st.band.bg + '" title="' + escapeHtml(GRADE_NOTE) + '">' + st.band.g + "</span></small></span>" +
        "</a>";
    }).join("");
    var moreLabel = state.chartAll ? "접기" : "평가 순위 " + list.length + "명 보기";
    var allPersons = groupPersons(winnerTerms());
    var unevaluated = Math.max(0, allPersons.length - list.length);
    // Only disclose full histories when the existing public overview has
    // returned all rows. Do not fetch additional data or add score/rank.
    var overviewRows = Array.isArray(state.progress?.rows) ? state.progress.rows : [];
    var completeOverview = Number(state.progress?.total) === overviewRows.length;
    var allPromises = Array.isArray(state.promises?.promises) ? state.promises.promises : [];
    var completePromises = Number(state.promises?.total) === allPromises.length;
    var evaluatedKeys = new Set(list.map(function (person) { return person.key; }));
    var unrankedRows = completeOverview ? allPersons.filter(function (person) {
      return !evaluatedKeys.has(person.key);
    }).map(function (person) {
      var row = person.primary;
      var history = presidentRows().filter(function (r) { return personKeyOf(r) === person.key; })
        .sort(function (a, b) { return String(a.election_date || "").localeCompare(String(b.election_date || "")); })
        .map(function (r) {
          var n = electionNoOf(r.election_title);
          return (Number.isFinite(n) ? "제" + n + "대" : String(r.election_title || "선거")) + " " + String(r.result || "결과 미상");
        }).join(" · ");
      var indirect = String(row.election_date || "").slice(0, 10) === "1960-08-12" &&
        electionNoOf(row.election_title) === 4;
      var countLabel = completePromises ? ((byCe[String(row.candidate_election_id)] || []).length
        ? "공약 " + (byCe[String(row.candidate_election_id)] || []).length + "건" : "공약 없음") : "";
      return '<a class="rank-row" href="/politicians/' + encodeURIComponent(person.candidateId) + '?ce=' +
        encodeURIComponent(String(row.candidate_election_id || "")) + '" aria-label="' + escapeHtml(person.name) + ' 선거 이력 보기">' +
        '<span class="rank-no" aria-hidden="true">—</span>' + avatarMarkup(row, "home-avatar-rank rank-photo", 30) +
        '<span class="rank-mid"><span class="rank-top"><b>' + escapeHtml(person.name) + '</b><span class="rank-meta">' +
        escapeHtml(person.range + " 당선" + (row.party ? " · " + row.party : "")) + '</span></span>' +
        '<span class="rank-sample">' + escapeHtml([indirect ? "국회 간선" : "", countLabel, history].filter(Boolean).join(" · ")) + '</span></span>' +
        '<span class="rank-val"><small>미평가</small></span></a>';
    }).join("") : "";
    var cohortNote = completeOverview
      ? "공개된 대통령 당선인 " + formatInt(allPersons.length) + "명 중 평가 점수가 있는 " + formatInt(list.length) + "명"
        + (unevaluated ? " · 미평가 " + formatInt(unevaluated) + "명(순위 제외)" : "")
      : "평가 점수가 있는 대통령 당선인 " + formatInt(list.length) + "명";
    var note = '<p class="section-note">' + cohortNote +
      ". 평가가 없는 임기는 0점이 아니라 미평가입니다. 여러 임기를 가진 인물은 평가 점수가 있는 임기 중 가장 최신 임기를 대표로 표시합니다. 평가 시점·표본 수가 달라 단순 비교에 주의하세요.</p>";
    var more = list.length > CHART_LIMIT
      ? '<div class="rank-more"><button type="button" data-chart-more>' + moreLabel + "</button></div>"
      : "";
    card.innerHTML = rows + unrankedRows + more + note;
  }

  /* ---------------- 최근 평가 피드 (honest snapshot labels) ---------------- */

  function hostOf(url) {
    try { return new URL(url).hostname.replace(/^www\./, ""); } catch (_e) { return ""; }
  }

  function loadRecent() {
    fetch("/api/recent-evaluations?limit=12", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (resp) {
        if (!resp.ok) throw new Error("recent failed");
        return resp.json();
      })
      .then(function (payload) {
        state.recent = payload;
        state.recentFetchedAt = Date.now();
        renderFeed();
      })
      .catch(function () {
        state.recent = { items: [] };
        state.recentFetchedAt = Date.now();
        renderFeed();
      });
  }

  function feedItems() {
    var items = Array.isArray(state.recent?.items) ? state.recent.items : [];
    return items.filter(function (item) { return item && (item.node_text || item.pledge_title); });
  }

  function newestEvalDate(items) {
    var best = "";
    (items || []).forEach(function (item) {
      var d = String(item?.evaluation_date || item?.updated_at || item?.created_at || "").slice(0, 10);
      if (d && d > best) best = d;
    });
    return best;
  }

  function sourceSummary(item) {
    var sources = Array.isArray(item?.sources) ? item.sources : [];
    if (!sources.length) return { label: "출처 미연결", host: "" };
    var first = sources[0] || {};
    var host = hostOf(first.url) || "";
    var label = host || first.title || "출처";
    return { label: label, host: host };
  }

  function evalCardHtml(item, index) {
    var sm = scoreMeta(item.score);
    var scoreTxt = item.score != null ? Number(item.score).toFixed(1) + "<small>점</small>" : "미평가";
    var src = sourceSummary(item);
    var dateLabel = fmtDot(item.evaluation_date || item.updated_at || item.created_at);
    return '<article class="eval-card" role="button" tabindex="0" data-eval-index="' + index + '" aria-label="' +
      escapeHtml(item.politician_name || "정치인") + " " + escapeHtml(item.node_text || "평가 항목") + ' 평가 상세 보기">' +
      '<span class="ev-top">' +
        '<span class="ev-who">' + escapeHtml(item.politician_name || "정치인") + " <small>" + escapeHtml(item.election_title || "") + "</small></span>" +
        '<span class="ev-date num">' + escapeHtml(dateLabel) + "</span>" +
        '<span class="score-badge" style="--c:' + sm.c + ";--cbg:" + sm.bg + '">' + scoreTxt + "</span>" +
      "</span>" +
      '<span class="ev-node">' + escapeHtml(item.node_text || "") + "</span>" +
      '<span class="ev-pledge">「' + escapeHtml(item.pledge_title || "") + "」</span>" +
      '<span class="ev-reason">' + escapeHtml(item.reason || "평가 이유가 등록되지 않았습니다.") + "</span>" +
      '<span class="ev-foot">' +
        '<span class="ev-src-chip"><svg viewBox="0 0 24 24"><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/></svg><span>' +
        escapeHtml(src.label) + "</span></span>" +
        '<span class="ev-more">평가 근거 보기 →</span>' +
      "</span>" +
      "</article>";
  }

  function renderFeed() {
    var listEl = document.getElementById("evalList");
    var peopleEl = document.getElementById("feedPeople");
    var dateEl = document.getElementById("feedDataDate");
    var chipEl = document.getElementById("feedFetchedChip");
    var noteEl = document.getElementById("feedSourceNote");
    if (!listEl) return;
    var items = feedItems();
    state.evalItems = items;

    var fetched = state.recentFetchedAt ? (v3().fmtKst ? v3().fmtKst(new Date(state.recentFetchedAt).toISOString()) : "") : "";
    var fetchedTime = state.recentFetchedAt && v3().fmtKstTime ? v3().fmtKstTime(new Date(state.recentFetchedAt).toISOString()) : "";
    if (chipEl) chipEl.innerHTML = "<i></i>" + (fetchedTime ? "API 조회 " + escapeHtml(fetchedTime) + " KST" : "API 조회");
    var newest = newestEvalDate(items);
    if (dateEl) dateEl.textContent = newest ? fmtDot(newest) : "";
    if (noteEl) {
      noteEl.innerHTML = "출처: candora.kr 공개 API <code>/api/recent-evaluations?limit=12</code> · " +
        (fetched ? escapeHtml(fetched) + " KST 조회 · " : "") + "목록은 페이지를 새로 열 때 갱신되는 조회 시점 스냅샷입니다.";
    }

    if (peopleEl) {
      var byPerson = {};
      var order = [];
      items.forEach(function (item) {
        var key = String(item.politician_id || item.politician_name || "");
        if (!key) return;
        if (!byPerson[key]) {
          byPerson[key] = { id: item.politician_id, name: item.politician_name || "정치인", election: item.election_title || "", count: 0 };
          order.push(key);
        }
        byPerson[key].count += 1;
      });
      peopleEl.innerHTML = order.map(function (key) {
        var p = byPerson[key];
        return '<a class="fperson" href="/scorecard?c=' + encodeURIComponent(String(p.id || "")) + '" aria-label="' + escapeHtml(p.name) + ' 성적표 보기">' +
          '<span class="fperson-ic" aria-hidden="true">' + escapeHtml(p.name.charAt(0)) + "</span>" +
          '<span class="fperson-name">' + escapeHtml(p.name) + "</span>" +
          "<small>" + escapeHtml(p.election) + "</small>" +
          '<span class="fcount">' + p.count + "건</span></a>";
      }).join("") +
        '<a class="fperson fperson-all" href="/scorecard"><span class="fperson-name">전체 성적표</span><small>→</small></a>';
    }

    if (!items.length) {
      listEl.innerHTML = '<p class="empty-note">최근 평가 목록을 불러오지 못했습니다. 잠시 후 페이지를 새로고침해 주세요.</p>';
      return;
    }
    var midAd = document.getElementById("feedAdMid");
    var cards = items.map(evalCardHtml);
    var cutoff = Math.min(4, cards.length);
    var html = cards.slice(0, cutoff).join("");
    if (midAd) {
      // clean slot ② — rendered only when ADSENSE_INPAGE is on with a slot id.
      html += midAd.outerHTML;
      midAd.parentNode.removeChild(midAd);
    }
    html += cards.slice(cutoff).join("");
    listEl.innerHTML = html;
  }

  function openEvalSheet(index) {
    var item = state.evalItems[index];
    var overlay = document.getElementById("overlayEval");
    var sheet = document.getElementById("evalSheet");
    if (!item || !overlay || !sheet) return;
    state.activeEvalIndex = index;
    // An Assembly feed item can be opened before the map tab was loaded.
    if (isAssemblyType(item.election_title) && !state.assemblyProgress && !state.assemblyLoading && !state.assemblyError) {
      loadAssemblyOverview();
    }
    var sm = scoreMeta(item.score);
    var matchingTerm = (state.progress?.rows || []).concat(state.assemblyProgress?.rows || []).find(function (row) {
      return String(row.candidate_id || "") === String(item.politician_id || "") &&
        String(row.election_title || "") === String(item.election_title || "");
    });
    var levelLabel = endedStatus(matchingTerm, item.score, item.score != null) || (item.score == null ? "미평가" : sm.label);
    var sources = Array.isArray(item.sources) ? item.sources : [];
    var sourceHtml = sources.map(function (s) {
      var url = String(s?.url || "").trim();
      if (/^https?:\/\//i.test(url)) {
        return '<a class="evs-src" href="' + escapeHtml(url) + '" target="_blank" rel="noopener"><b>' +
          escapeHtml(s.title || hostOf(url) || "출처") + "</b><span>" + escapeHtml(hostOf(url)) + " ↗</span></a>";
      }
      return '<div class="evs-src"><b>' + escapeHtml(s?.title || "출처") + "</b></div>";
    }).join("") || '<p class="evs-none">연결된 출처가 없습니다.</p>';
    var dateLabel = fmtDot(item.evaluation_date || item.updated_at || item.created_at);
    var compactPledge = (state.promises?.promises || []).find(function(p){return String(p.pledge_id) === String(item.pledge_id);});
    var nativeCe = compactPledge && String(compactPledge.candidate_election_id || "");
    var nativeLink = nativeCe && presidentRows().some(function(r){return String(r.candidate_election_id) === nativeCe && Number(r.evaluated_count || 0) > 0 && String(r.result || "") === "당선";})
      ? "/scorecard?ce=" + encodeURIComponent(nativeCe) + "&pledge=" + encodeURIComponent(String(item.pledge_id || "")) : item.pledge_url;
    sheet.innerHTML =
      '<div class="sheet-grip"></div>' +
      '<div class="evs-head">' +
        '<span class="evs-photo evs-initials" aria-hidden="true">' + escapeHtml(String(item.politician_name || "?").charAt(0)) + "</span>" +
        '<div class="evs-who"><p class="evs-kicker">최근 평가 상세 · ' + escapeHtml(dateLabel) + "</p>" +
          "<h3>" + escapeHtml(item.politician_name || "정치인") + " <small>" + escapeHtml(item.election_title || "") + "</small></h3></div>" +
        '<span class="score-badge lg" style="--c:' + sm.c + ";--cbg:" + sm.bg + '">' +
          (item.score != null ? Number(item.score).toFixed(1) + "<small>점</small>" : "미평가") + "</span>" +
      "</div>" +
      '<div class="evs-meta">' +
        '<span class="evs-level" style="--c:' + sm.c + ";--cbg:" + sm.bg + '">' + escapeHtml(levelLabel) + "</span>" +
        '<span class="evs-meta-item">0~5점 만점</span>' +
        (item.progress_rate != null ? '<span class="evs-meta-item">이행률 ' + Math.round(Number(item.progress_rate)) + "%</span>" : "") +
        '<span class="evs-meta-item">' + escapeHtml(item.evaluator || "평가자") + "</span>" +
      "</div>" +
      '<div class="evs-block"><p class="evs-label">평가 항목</p><p class="evs-node">' + escapeHtml(item.node_text || "") + "</p></div>" +
      '<div class="evs-block"><p class="evs-label">해당 공약</p><p class="evs-pledge">「' + escapeHtml(item.pledge_title || "") + "」</p></div>" +
      '<div class="evs-block"><p class="evs-label">평가 이유</p><p class="evs-reason">' + escapeHtml(item.reason || "평가 이유가 등록되지 않았습니다.") + "</p></div>" +
      '<div class="evs-block"><p class="evs-label">근거 출처</p>' + sourceHtml + "</div>" +
      '<div class="evs-actions">' +
        (nativeLink ? '<a class="v3-btn navy" href="' + escapeHtml(nativeLink) + '">성적표에서 이 공약 보기 →</a>' : "") +
        '<button type="button" class="v3-btn ghost" data-close="eval">닫기</button>' +
      "</div>";
    overlay.classList.add("open");
    document.body.style.overflow = "hidden";
  }

  function closeOverlay(overlay) {
    if (!overlay) return;
    overlay.classList.remove("open");
    if (!document.querySelector(".v3-overlay.open")) document.body.style.overflow = "";
  }

  /* ---------------- 국회의원 탭: 17개 시·도 실제 지도 (switch-compatible) ---------------- */

  function assemblyMembers() {
    var rows = Array.isArray(state.assemblyProgress?.rows) ? state.assemblyProgress.rows : [];
    var latest = rows.find(function (row) { return isAssemblyType(row?.election_type); });
    if (!latest) return [];
    var seen = new Set();
    // For the map use elected members of the newest disclosed assembly
    // election, not whichever election happened to be latest per person.
    return rows.filter(function (row) {
      var id = String(row?.candidate_id || "");
      if (!id || seen.has(id) || String(row.election_id) !== String(latest.election_id) ||
          !isWinnerRow(row)) return false;
      seen.add(id);
      return true;
    }).map(function (row) {
      return {...row, id: row.candidate_id, name: row.candidate_name, image: row.candidate_image};
    });
  }

  function loadAssemblyOverview() {
    if (state.assemblyLoading || state.assemblyProgress) return;
    state.assemblyLoading = true;
    state.assemblyError = false;
    renderAssembly();
    loadSource("assemblyProgress", function (data) {
      state.assemblyProgress = data;
      state.assemblyLoading = false;
      state.assemblyError = !data;
      renderAssembly();
      var overlay = document.getElementById("overlayEval");
      if (data && overlay?.classList.contains("open") && Number.isInteger(state.activeEvalIndex)) openEvalSheet(state.activeEvalIndex);
    });
  }

  function regionOfMember(member) {
    var district = String(member?.district || "");
    if (!district) return "비례대표";
    if (district.indexOf("비례") !== -1) return "비례대표";
    for (var i = 0; i < REGION_META.length; i += 1) {
      var name = REGION_META[i][0];
      var keys = REGION_MATCH[name] || [name];
      for (var k = 0; k < keys.length; k += 1) {
        if (district.indexOf(keys[k]) !== -1) return name;
      }
    }
    return "기타";
  }

  function _hex2rgb(h) {
    h = String(h).replace("#", "");
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  function _rgb2hex(c) {
    return "#" + c.map(function (x) { return ("0" + Math.round(x).toString(16)).slice(-2); }).join("").toUpperCase();
  }
  function _ramp(t) {
    t = Math.max(0, Math.min(1, t));
    for (var i = 0; i < RAMP.length - 1; i += 1) {
      var t0 = RAMP[i][0], c0 = RAMP[i][1], t1 = RAMP[i + 1][0], c1 = RAMP[i + 1][1];
      if (t <= t1) {
        var A = _hex2rgb(c0), B = _hex2rgb(c1);
        var k = (t - t0) / (t1 - t0);
        return _rgb2hex([A[0] + (B[0] - A[0]) * k, A[1] + (B[1] - A[1]) * k, A[2] + (B[2] - A[2]) * k]);
      }
    }
    return RAMP[RAMP.length - 1][1];
  }
  function _lum(hexc) {
    var rgb = _hex2rgb(hexc).map(function (v) {
      v = v / 255;
      return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
  }
  function _contrast(a, b) {
    var la = _lum(a), lb = _lum(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }
  function _textInk(bg) {
    return _contrast(bg, "#FFFFFF") > _contrast(bg, INK) ? "#FFFFFF" : INK;
  }

  function regionCounts() {
    var counts = {};
    REGION_META.forEach(function (r) { counts[r[0]] = 0; });
    counts["비례대표"] = 0;
    assemblyMembers().forEach(function (m) {
      var r = regionOfMember(m);
      counts[r] = (counts[r] || 0) + 1;
    });
    return counts;
  }

  function mapSvgHtml(counts) {
    var geo = window.CANDORA_SIDO_GEO;
    if (!geo || !geo.regions) return "";
    var maxCount = 1;
    Object.keys(counts).forEach(function (k) { if (counts[k] > maxCount) maxCount = counts[k]; });
    var byCode = {};
    REGION_META.forEach(function (r) {
      var short = r[0], code = r[1];
      var cnt = counts[short] || 0;
      var fill = _ramp(Math.sqrt(cnt / maxCount));
      var label = geo.regions[code] && geo.regions[code].label ? geo.regions[code].label : [0, 0];
      var ov = LABEL_OVERRIDE[code] || [0, 0];
      byCode[code] = {
        name: short, code: code, full: r[2], count: cnt, fill: fill, tink: _textInk(fill),
        x: Math.round((label[0] + ov[0]) * 10) / 10, y: Math.round((label[1] + ov[1]) * 10) / 10,
      };
    });
    var parts = [];
    parts.push('<svg viewBox="0 0 1000 1356" preserveAspectRatio="xMidYMid meet" role="img" aria-label="대한민국 17개 시·도 지도. 색이 진할수록 공개된 해당 지역 국회의원이 많습니다.">');
    MAP_ORDER.forEach(function (code) {
      var r = byCode[code];
      var d = geo.regions[code] ? geo.regions[code].d : "";
      parts.push('<path class="prov" data-region="' + escapeHtml(r.name) + '" d="' + d + '" fill="' + r.fill + '"><title>' + escapeHtml(r.name) + " " + r.count + "명</title></path>");
    });
    parts.push('<path id="map-halo" class="prov-halo" d=""/>');
    parts.push('<g class="map-labels" aria-hidden="true">');
    MAP_ORDER.forEach(function (code) {
      var r = byCode[code];
      var cls = r.tink === "#FFFFFF" ? "on-dark" : "on-light";
      if (LABEL_BOTH.indexOf(code) !== -1) {
        parts.push('<g class="rlab" data-region="' + escapeHtml(r.name) + '">' +
          '<text class="lbl-name ' + cls + '" x="' + r.x + '" y="' + (r.y - 4).toFixed(1) + '">' + escapeHtml(r.name) + "</text>" +
          '<text class="lbl-num ' + cls + '" x="' + r.x + '" y="' + (r.y + 31).toFixed(1) + '">' + r.count + "</text></g>");
      } else if (LABEL_VERTICAL[code]) {
        var chars = r.name.split("");
        parts.push('<g class="rlab" data-region="' + escapeHtml(r.name) + '">' +
          '<text class="lbl-sm ' + cls + '" x="' + r.x + '" y="' + (r.y + 4).toFixed(1) + '">' + escapeHtml(chars[0]) + "</text>" +
          '<text class="lbl-sm ' + cls + '" x="' + r.x + '" y="' + (r.y + 30).toFixed(1) + '">' + escapeHtml(chars[1] || "") + "</text></g>");
      } else if (LABEL_NAME.indexOf(code) !== -1) {
        parts.push('<g class="rlab" data-region="' + escapeHtml(r.name) + '">' +
          '<text class="lbl-sm ' + cls + '" x="' + r.x + '" y="' + (r.y + 9).toFixed(1) + '">' + escapeHtml(r.name) + "</text></g>");
      }
    });
    parts.push("</g>");
    var inset = geo.inset || [950, 164, 39, 51];
    parts.push('<rect class="dokdo-inset" x="' + inset[0] + '" y="' + inset[1] + '" width="' + inset[2] + '" height="' + inset[3] + '" rx="7"/>');
    parts.push('<text class="dokdo-txt" x="975" y="' + (inset[1] + inset[3] + 22) + '">독도</text>');
    parts.push("</svg>");
    return parts.join("");
  }

  function partyBreakdown(list) {
    var cnt = {};
    list.forEach(function (m) {
      var p = String(m.party || "무소속");
      cnt[p] = (cnt[p] || 0) + 1;
    });
    return Object.keys(cnt).map(function (p) {
      return { p: p, n: cnt[p], c: PARTY_COLORS[p] || "#9AA4B2" };
    }).sort(function (a, b) { return b.n - a.n || a.p.localeCompare(b.p); });
  }

  function barSegsHtml(bd) {
    return bd.map(function (b) {
      return '<i style="flex:' + b.n + ' 1 0;background:' + b.c + '"></i>';
    }).join("");
  }

  function membersInRegion(region) {
    return assemblyMembers().filter(function (m) {
      return region === "all" || regionOfMember(m) === region;
    });
  }

  function ensureAssemblyShell() {
    var canvas = document.getElementById("mapCanvas");
    if (!canvas || canvas.getAttribute("data-map-built") === "1") return;
    var counts = regionCounts();
    canvas.innerHTML = mapSvgHtml(counts) + '<span class="pin" id="mapPin"></span><span class="map-badge" id="mapBadge"></span>';
    canvas.setAttribute("data-map-built", "1");
    canvas.addEventListener("click", function (ev) {
      var path = ev.target && ev.target.closest ? ev.target.closest(".prov") : null;
      if (!path) return;
      var region = path.getAttribute("data-region");
      if (region) {
        state.region = region;
        state.asmLimit = 12;
        renderAssembly();
      }
    });
  }

  function renderAssembly() {
    var total = assemblyMembers().length;
    var assemblySection = document.querySelector('[data-office-section="국회의원"]');
    if (assemblySection && state.tab === "asm" && total) {
      assemblySection.hidden = false;
    }
    var counts = regionCounts();
    ensureAssemblyShell();

    var emptyNote = document.getElementById("asmEmptyNote");
    if (emptyNote) emptyNote.hidden = total > 0;

    var chipBox = document.getElementById("regionChips");
    if (chipBox) {
      var chips = ['<button type="button" class="reg-chip ' + (state.region === "all" ? "active" : "") + '" data-region="all"><span>전체</span><b>' + total + "</b></button>"];
      REGION_META.forEach(function (r) {
        chips.push('<button type="button" class="reg-chip ' + (state.region === r[0] ? "active" : "") + '" data-region="' + escapeHtml(r[0]) + '"><span>' + escapeHtml(r[0]) + "</span><b>" + (counts[r[0]] || 0) + "</b></button>");
      });
      chips.push('<button type="button" class="reg-chip reg-wide ' + (state.region === "비례대표" ? "active" : "") + '" data-region="비례대표"><span>비례대표</span><b>' + (counts["비례대표"] || 0) + "</b></button>");
      chipBox.innerHTML = chips.join("");
    }

    var legend = document.getElementById("mapLegend");
    if (legend && !legend.getAttribute("data-done")) {
      legend.innerHTML = '<span class="legend-min">적음</span><i class="legend-bar" style="background:linear-gradient(90deg,#E6EEFC,#A9C2F3,#5A85DD,#224C9E,#0F2440)"></i><span class="legend-max">많음</span><span class="legend-note">시·도별 공개 국회의원 수</span>';
      legend.setAttribute("data-done", "1");
    }

    var selectedList = membersInRegion(state.region);
    var bd = partyBreakdown(selectedList);
    if (state.asmParty !== "all" && !bd.some(function (b) { return b.p === state.asmParty; })) state.asmParty = "all";

    var partyBox = document.getElementById("asmPartyChips");
    if (partyBox) {
      partyBox.innerHTML = '<button type="button" class="party-chip ' + (state.asmParty === "all" ? "active" : "") + '" data-asm-party="all"><span>전체 정당</span><b>' + selectedList.length + "</b></button>" +
        bd.map(function (b) {
          return '<button type="button" class="party-chip ' + (state.asmParty === b.p ? "active" : "") + '" data-asm-party="' + escapeHtml(b.p) + '" style="--c:' + b.c + '"><i></i><span>' + escapeHtml(b.p) + "</span><b>" + b.n + "</b></button>";
        }).join("");
    }

    // map highlight / pin / badge
    var canvas = document.getElementById("mapCanvas");
    if (canvas) {
      var selPath = null;
      Array.prototype.forEach.call(canvas.querySelectorAll(".prov"), function (p) {
        var on = p.getAttribute("data-region") === state.region;
        p.classList.toggle("sel", on);
        if (on) selPath = p;
      });
      var halo = document.getElementById("map-halo");
      if (halo) halo.setAttribute("d", selPath ? selPath.getAttribute("d") : "");
      var pin = document.getElementById("mapPin");
      var info = null;
      if (state.region !== "all" && state.region !== "비례대표") {
        var geo = window.CANDORA_SIDO_GEO;
        var meta = REGION_META.filter(function (r) { return r[0] === state.region; })[0];
        if (meta && geo && geo.regions[meta[1]]) {
          var label = geo.regions[meta[1]].label || [0, 0];
          var ov = LABEL_OVERRIDE[meta[1]] || [0, 0];
          info = { x: label[0] + ov[0], y: label[1] + ov[1] };
        }
      }
      if (pin) {
        if (info) {
          pin.style.display = "";
          pin.style.left = (info.x / 10) + "%";
          pin.style.top = (info.y / 13.56) + "%";
        } else {
          pin.style.display = "none";
        }
      }
      var badge = document.getElementById("mapBadge");
      if (badge) {
        badge.innerHTML = "<i></i>" + escapeHtml(state.region === "all" ? "전체" : state.region) + "<b>" + selectedList.length + "명</b>";
      }
    }

    var selBox = document.getElementById("selBox");
    if (selBox) {
      var dots = bd.slice(0, 3).map(function (b) {
        return '<span><i style="background:' + b.c + '"></i>' + escapeHtml(b.p) + " " + b.n + "</span>";
      }).join("") + (bd.length > 3 ? '<span><i style="background:#9AA4B2"></i>+' + (bd.length - 3) + "</span>" : "");
      selBox.innerHTML =
        '<span class="sel-pill"><i></i>' + (state.region === "all" ? "전체 지역" : (state.region === "비례대표" ? "비례대표" : "선택한 지역")) + "</span>" +
        '<div class="sel-name">' + escapeHtml(state.region === "all" ? "전체" : state.region) + "</div>" +
        '<div class="sel-count"><b>' + selectedList.length + "</b><span>명</span></div>" +
        '<div class="sel-bar">' + barSegsHtml(bd) + "</div>" +
        '<div class="sel-legend">' + (dots || '<span>표시할 국회의원이 없습니다</span>') + "</div>" +
        '<div class="sel-hint">' + (total ? "지도나 아래 칩을 눌러 다른 시·도를 골라요" : "국회의원 공약이 공개되면 시·도별로 표시됩니다") + "</div>";
    }

    var rn = document.getElementById("resName"), rf = document.getElementById("resFull"), rc = document.getElementById("resCount"), rb = document.getElementById("resBar"), rk = document.getElementById("resKicker");
    if (rn) rn.textContent = state.region === "all" ? "전체" : state.region;
    if (rf) {
      var fullMeta = REGION_META.filter(function (r) { return r[0] === state.region; })[0];
      rf.textContent = state.region === "all" ? "17개 시·도 + 비례대표" : (state.region === "비례대표" ? "비례대표" : (fullMeta ? fullMeta[2] : ""));
    }
    if (rk) rk.innerHTML = "선택한 지역 · <span>" + (state.region === "비례대표" ? "비례대표" : "지역구") + "</span>";
    if (rc) rc.textContent = selectedList.length;
    if (rb) rb.innerHTML = barSegsHtml(bd);

    // member cards
    var q = String(state.asmQuery || "").trim().toLowerCase();
    var tokens = q ? q.split(/\s+/).filter(Boolean) : [];
    var list = selectedList.filter(function (m) {
      if (state.asmParty !== "all" && String(m.party || "") !== state.asmParty) return false;
      if (tokens.length) {
        var hay = [m.name, m.party, m.district, regionOfMember(m)].join(" ").toLowerCase();
        if (!tokens.every(function (tk) { return hay.indexOf(tk) !== -1; })) return false;
      }
      return true;
    });
    var summary = document.getElementById("asmSummary");
    if (summary) {
      var cond = [state.region === "all" ? "전체 지역" : state.region, state.asmParty === "all" ? "전체 정당" : state.asmParty];
      if (q) cond.push("‘" + q + "’ 검색");
      summary.innerHTML = "<span><b>" + escapeHtml(cond.join(" · ")) + "</b> · <b>" + list.length + "명</b>" +
        (list.length > state.asmLimit ? " 중 " + state.asmLimit + "명 표시" : "") + "</span>" +
        '<span class="asm-summary-note">공개된 당선인 기준 · 낙선자 제외</span>';
    }
    var grid = document.getElementById("asmMemberGrid");
    var more = document.getElementById("asmMore");
    if (grid) {
      if (!list.length) {
        grid.innerHTML = '<div class="empty-note" style="grid-column:1 / -1">' +
          (state.assemblyLoading ? "국회의원 데이터를 불러오는 중입니다." : state.assemblyError ? "국회의원 데이터를 불러오지 못했습니다. 잠시 후 다시 확인해 주세요." : total ? "조건에 맞는 국회의원이 없습니다." : "국회의원 공약 데이터는 평가가 완료된 공약부터 차례로 공개됩니다.") +
          "</div>";
      } else {
        var show = list.slice(0, state.asmLimit);
        grid.innerHTML = show.map(function (m) {
          var pc = PARTY_COLORS[m.party] || "#9AA4B2";
          var meta = String(m.district || "").trim() || (regionOfMember(m) === "비례대표" ? "비례대표" : regionOfMember(m));
          var img = safeImageUrl(m.image);
          var photo = img
            ? '<img class="mcard-photo" src="' + escapeHtml(img) + '" alt="' + escapeHtml(m.name || "") + '" width="46" height="58" loading="lazy" decoding="async">'
            : '<span class="mcard-photo mcard-initials" aria-hidden="true">' + escapeHtml(String(m.name || "?").charAt(0)) + "</span>";
          return '<a class="mcard" href="/politicians/' + encodeURIComponent(String(m.id || "")) + '" aria-label="' + escapeHtml(m.name || "") + ' 상세 보기">' +
            '<span class="mcard-top">' + photo +
              '<span class="mcard-info"><span class="mcard-name">' + escapeHtml(m.name || "") + "</span>" +
              '<span class="mcard-party" style="--pc:' + pc + '"><i></i><span>' + escapeHtml(m.party || "무소속") + "</span></span></span>" +
            "</span>" +
            '<span class="mcard-dist">' + escapeHtml(meta) + "</span>" +
            '<span class="mcard-foot"><span class="mcard-status"><i></i>' + escapeHtml(m.election_title || "국회의원") + '</span><span class="mcard-go" aria-hidden="true">→</span></span>' +
            "</a>";
        }).join("");
      }
    }
    if (more) {
      var rest = list.length - state.asmLimit;
      more.innerHTML = rest > 0
        ? '<button type="button" data-asm-more>더보기 · 남은 ' + rest + "명</button><small>" + list.length + "명 중 " + state.asmLimit + "명 표시</small>"
        : (list.length ? "<small>" + list.length + "명 모두 표시했습니다</small>" : "");
    }

    // party chart
    var chart = document.getElementById("asmChartCard");
    if (chart) {
      var winners = assemblyMembers();
      if (!winners.length) {
        chart.innerHTML = '<p class="empty-note">국회의원 데이터가 공개되면 정당별 구성이 이곳에 표시됩니다. 현재 공개 범위: 대통령 선거 당선인 공약.</p>';
      } else {
        var parties = partyBreakdown(winners);
        var totalN = winners.length || 1;
        var split = parties.map(function (p) {
          return '<i style="width:' + (p.n / totalN * 100).toFixed(2) + "%;background:" + p.c + '"></i>';
        }).join("");
        var rows = parties.map(function (p, i) {
          var pct = Math.round(p.n / totalN * 1000) / 10;
          return '<div class="rank-row asm-row" style="cursor:default">' +
            '<span class="rank-no num">' + pad2(i + 1) + "</span>" +
            '<span class="rank-dot" style="background:' + p.c + '"></span>' +
            '<span class="rank-mid"><span class="rank-top"><b>' + escapeHtml(p.p) + '</b><span class="rank-meta">' + pct + '%</span></span>' +
            '<span class="rank-bar"><i style="width:' + pct + "%;background:" + p.c + '"></i></span></span>' +
            '<span class="rank-val"><b>' + p.n + "석</b><small>" + pct + "%</small></span></div>";
        }).join("");
        chart.innerHTML = '<div style="padding:12px 12px 4px"><div class="party-split">' + split + "</div></div>" + rows;
      }
    }
  }

  /* ---------------- 현재 대통령 / 주제 / 검색 ---------------- */

  function renderCurrentPresident(presidentRows) {
    var container = document.getElementById("homeCurrentPresident");
    if (!container) return;
    var winners = (presidentRows || []).filter(isWinnerRow).sort(function (a, b) {
      return String(b.election_date || "").localeCompare(String(a.election_date || ""));
    });
    var latest = winners[0];
    if (!latest) {
      container.innerHTML = '<p class="home-current-loading">현 대통령 정보를 불러오지 못했습니다.</p>';
      return;
    }
    var evaluated = Number(latest.evaluated_count || 0);
    var target = Number(latest.target_count || 0);
    var hasScore = evaluated > 0 && latest.avg_progress != null;
    var scoreText = hasScore
      ? formatScore(latest.avg_progress) + "/5점 · 평가 " + formatInt(evaluated) + "/" + formatInt(target) + "개 항목"
      : "미평가 (0점과 다릅니다) · 평가 대상 " + formatInt(target) + "개 항목";
    var st = termStats(latest, pledgesByCe());
    container.innerHTML =
      '<span class="pcard-badge" style="position:static;transform:none;display:inline-flex">현 대통령 · 임기 중</span>' +
      '<div class="home-current-head">' +
        avatarMarkup(latest, "home-avatar-current", 72) +
        '<span class="home-current-main">' +
          '<a class="home-current-name" href="/scorecard?ce=' + encodeURIComponent(String(latest.candidate_election_id || "")) + '">' +
            escapeHtml(latest.candidate_name) + "</a>" +
          '<span class="home-current-score">' + escapeHtml(scoreText) + "</span>" +
          (hasScore ? scoreBarMarkup(latest.avg_progress, true) : '<span class="home-unevaluated">미평가</span>') +
        "</span>" +
      "</div>" +
      '<p class="home-current-sub">' + escapeHtml([latest.election_title, latest.party, "공약 " + formatInt(st.pledgeCount) + "건"].filter(Boolean).join(" · ")) + "</p>" +
      (hasScore ? '<p class="sample-meta">등급 ' + st.band.g + " (" + st.band.label + ") · " + escapeHtml(GRADE_NOTE) + "</p>" : "");
  }

  function renderTopics(promises) {
    var container = document.getElementById("homeTopics");
    if (!container) return;
    // Winners first, matching the explore list's default scope: the
    // count here must equal the list result after the click.
    var winnerPromises = promises.filter(function (row) {
      return String(row?.result || "").indexOf("당선") !== -1;
    });
    var counts = TOPIC_GROUPS.map(function (group) {
      var count = winnerPromises.filter(function (row) {
        var category = String(row?.category || "");
        return group.keywords.some(function (keyword) {
          return category.indexOf(keyword) !== -1;
        });
      }).length;
      return { label: group.label, count: count };
    }).filter(function (group) { return group.count > 0; })
      .sort(function (a, b) { return b.count - a.count; });
    // Show every topic group the explore dropdown offers (no top-8 cut).
    if (!counts.length) {
      container.innerHTML = '<p class="empty-note">주제별 공약 수를 불러오지 못했습니다.</p>';
      return;
    }
    container.innerHTML = counts.map(function (group) {
      var topicHref = "/promises?topic=" + encodeURIComponent(group.label);
      return '<a class="topic-chip-v3" href="' + topicHref + '">' +
        "<span>" + escapeHtml(group.label) + "</span><b>" + formatInt(group.count) + "건</b></a>";
    }).join("");
  }

  function setupSearch() {
    var input = document.getElementById("v3HomeSearchInput");
    var drop = document.getElementById("v3HomeSearchDrop");
    if (!input || !drop) return;
    function items() {
      var out = [];
      var pols = Array.isArray(state.politicians?.politicians) ? state.politicians.politicians : [];
      var nameById = {};
      pols.forEach(function (p) { if (p && p.id) nameById[String(p.id)] = p.name || ""; });
      // 인물(당선인)은 평가 점수가 있는 임기를 1명당 1건으로 묶는다.
      // 대표(가장 최신) 임기 기준으로 보여주고 /scorecard?ce=<대표 임기 ce>로 연결한다.
      var persons = evaluatedPersons();
      var personById = {};
      persons.forEach(function (p) { if (p.candidateId) personById[String(p.candidateId)] = p; });
      var seenPersons = {};
      function pushPerson(person) {
        if (!person || seenPersons[person.key]) return;
        seenPersons[person.key] = true;
        var pr = person.primary;
        var st = termStats(pr, pledgesByCe());
        out.push({
          kind: "대통령",
          label: person.name + " · " + person.range + " 대통령",
          sub: [person.party, person.range + " " + st.pct.toFixed(1) + "% (" + formatScore(st.score) + "점)",
            person.multi ? person.terms.length + "개 임기" : ""].filter(Boolean).join(" · "),
          href: "/scorecard?ce=" + encodeURIComponent(String(pr.candidate_election_id || "")),
        });
      }
      pols.forEach(function (p) {
        if (!p || !p.name) return;
        var person = personById[String(p.id)] || null;
        if (person) { pushPerson(person); return; }
        out.push({ kind: "정치인", label: p.name, sub: p.election_title || p.party || "", href: "/politicians/" + encodeURIComponent(String(p.id)) });
      });
      // 평가 완료 당선인이 /api/politicians 목록에 없어도 인물 1건은 남긴다.
      persons.forEach(pushPerson);
      var ple = Array.isArray(state.promises?.promises) ? state.promises.promises : [];
      ple.forEach(function (p) {
        if (!p || !p.promise_title) return;
        out.push({ kind: "공약", label: p.promise_title, sub: [nameById[String(p.candidate_id || "")], p.election_title, p.category].filter(Boolean).join(" · "), href: "/promises/" + encodeURIComponent(String(p.pledge_id || "")) });
      });
      return out;
    }
    function renderDrop() {
      var q = String(input.value || "").trim().toLowerCase();
      if (!q) { drop.classList.remove("open"); drop.innerHTML = ""; return; }
      var all = items();
      var hits = all.filter(function (it) {
        return (it.label + " " + it.sub).toLowerCase().indexOf(q) !== -1;
      }).slice(0, 7);
      if (!hits.length) {
        drop.innerHTML = '<div class="search-empty">결과가 없습니다. 검색어를 바꿔 보세요.</div>';
      } else {
        drop.innerHTML = hits.map(function (it) {
          return '<a class="sr" href="' + it.href + '"><span class="sr-ic" aria-hidden="true">' + escapeHtml(it.label.charAt(0)) + "</span>" +
            '<span class="sr-tx"><span class="sr-t">' + escapeHtml(it.label) + '</span><span class="sr-s">' + escapeHtml(it.sub) + "</span></span>" +
            '<span class="sr-tag">' + escapeHtml(it.kind) + "</span></a>";
        }).join("");
      }
      drop.classList.add("open");
    }
    input.addEventListener("input", renderDrop);
    input.addEventListener("focus", renderDrop);
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { drop.classList.remove("open"); }
      if (ev.key === "Enter") {
        ev.preventDefault();
        var first = drop.querySelector("a.sr");
        if (first) window.location.href = first.getAttribute("href");
        else window.location.href = "/promises";
      }
    });
    document.addEventListener("click", function (ev) {
      // 인기 검색 칩 클릭은 무시한다 — 칩 핸들러가 renderDrop()으로 연 드롭다운을
      // 이 document 핸들러가 "drop 밖 클릭"으로 판정해 즉시 닫아버리던 버그(F1).
      if (ev.target && ev.target.closest && ev.target.closest("[data-v3-quick]")) return;
      if (!drop.contains(ev.target) && ev.target !== input) drop.classList.remove("open");
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-v3-quick]"), function (chip) {
      chip.addEventListener("click", function () {
        input.value = chip.getAttribute("data-v3-quick") || "";
        input.focus();
        renderDrop();
      });
    });
  }

  function setupTabs() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-v3-tab]"), function (btn) {
      btn.addEventListener("click", function () {
        var tab = btn.getAttribute("data-v3-tab") === "asm" ? "asm" : "pres";
        state.tab = tab;
        var pres = document.getElementById("tabPres");
        var asm = document.getElementById("tabAsm");
        if (pres) pres.hidden = tab !== "pres";
        if (asm) asm.hidden = tab !== "asm";
        Array.prototype.forEach.call(document.querySelectorAll("[data-v3-tab]"), function (b) {
          var on = b.getAttribute("data-v3-tab") === tab;
          b.classList.toggle("active", on);
          b.setAttribute("aria-selected", on ? "true" : "false");
        });
        if (tab === "asm") { renderAssembly(); loadAssemblyOverview(); }
      });
    });
  }

  function setupDelegation() {
    document.addEventListener("click", function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      var sortBtn = t.closest("[data-chart-sort]");
      if (sortBtn) {
        state.chartSort = sortBtn.getAttribute("data-chart-sort") === "era" ? "era" : "score";
        renderChart();
        return;
      }
      if (t.closest("[data-chart-more]")) {
        state.chartAll = !state.chartAll;
        renderChart();
        return;
      }
      var regionBtn = t.closest("[data-region]");
      if (regionBtn && regionBtn.tagName === "BUTTON") {
        state.region = regionBtn.getAttribute("data-region") || "all";
        state.asmLimit = 12;
        renderAssembly();
        return;
      }
      var partyBtn = t.closest("[data-asm-party]");
      if (partyBtn) {
        state.asmParty = partyBtn.getAttribute("data-asm-party") || "all";
        state.asmLimit = 12;
        renderAssembly();
        return;
      }
      if (t.closest("[data-asm-more]")) {
        state.asmLimit += 12;
        renderAssembly();
        return;
      }
      if (t.closest("[data-asm-reset]")) {
        state.region = "all";
        state.asmParty = "all";
        state.asmQuery = "";
        state.asmLimit = 12;
        var inp = document.getElementById("asmSearchInput");
        if (inp) inp.value = "";
        renderAssembly();
        return;
      }
      var card = t.closest("[data-eval-index]");
      if (card) {
        openEvalSheet(Number(card.getAttribute("data-eval-index")));
        return;
      }
      var closer = t.closest("[data-close]");
      if (closer) {
        closeOverlay(closer.closest(".v3-overlay"));
        return;
      }
      var overlay = t.classList && t.classList.contains("v3-overlay") ? t : null;
      if (overlay) closeOverlay(overlay);
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        Array.prototype.forEach.call(document.querySelectorAll(".v3-overlay.open"), closeOverlay);
      }
      if ((ev.key === "Enter" || ev.key === " ") && ev.target && ev.target.getAttribute && ev.target.getAttribute("data-eval-index") != null) {
        ev.preventDefault();
        openEvalSheet(Number(ev.target.getAttribute("data-eval-index")));
      }
    });
  }

  function bindAssemblyControls() {
    var inp = document.getElementById("asmSearchInput");
    if (inp) {
      inp.addEventListener("input", function () {
        state.asmQuery = inp.value || "";
        state.asmLimit = 12;
        renderAssembly();
      });
    }
  }

  function init() {
    if (!document.getElementById("homeMetrics")) return;
    setupTabs();
    setupDelegation();
    setupSearch();
    bindAssemblyControls();
    setupScrollHint();
    loadRecent();

    loadSource("progress", function (data) {
      state.progress = data;
      if (data) {
        renderMetrics();
        renderCurrentPresident(presidentRows());
        renderFeatured();
        renderChart();
        renderAssembly();
      } else {
        var ranking = document.getElementById("chartCard");
        if (ranking) {
          ranking.innerHTML = '<p class="empty-note">이행 점수를 불러오지 못했습니다. 잠시 후 새로고침해 주세요.</p>';
        }
      }
    });

    loadSource("politicians", function (data) {
      state.politicians = data;
      renderMetrics();
      renderAssembly();
    });

    loadSource("promises", function (data) {
      state.promises = data;
      renderMetrics();
      var rows = Array.isArray(data?.promises) ? data.promises : null;
      if (rows) {
        renderTopics(rows);
        renderFeatured();
        renderChart();
        renderCurrentPresident(presidentRows());
        renderAssembly();
      } else {
        var topics = document.getElementById("homeTopics");
        if (topics) topics.innerHTML = '<p class="empty-note">주제별 공약 수를 불러오지 못했습니다.</p>';
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
