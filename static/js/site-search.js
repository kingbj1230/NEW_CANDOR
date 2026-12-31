/* Candora integrated search: politicians, pledges, elections.
   Data loads lazily on first focus/input so pages pay nothing
   until the visitor actually searches. Existing public APIs only. */
(function () {
  "use strict";
  var form = document.getElementById("siteSearchForm");
  var input = document.getElementById("siteSearchInput");
  var box = document.getElementById("siteSearchResults");
  if (!form || !input || !box) return;

  var cache = null;
  var loading = null;
  var renderSequence = 0;

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  var SESSION_CACHES = [
    { key: "politician_list_cache_v20261222", field: "politicians" },
    { key: "promise_cards_cache_v20261222", field: "promises" }
  ];
  var SESSION_STALE_MS = 10 * 60 * 1000;

  function readSessionCache(spec) {
    try {
      var raw = sessionStorage.getItem(spec.key);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      var age = Date.now() - Number(parsed?.savedAt || 0);
      if (!parsed?.savedAt || age < 0 || age > SESSION_STALE_MS) return null;
      return Array.isArray(parsed[spec.field]) && parsed[spec.field].length
        ? parsed : null;
    } catch (_err) {
      return null;
    }
  }

  function writeSessionCache(spec, payload) {
    try {
      var row = {};
      row[spec.field] = Array.isArray(payload?.[spec.field]) ? payload[spec.field] : [];
      if (spec.field === "promises") {
        row.candidates = Array.isArray(payload?.candidates) ? payload.candidates : [];
      }
      row.savedAt = Date.now();
      sessionStorage.setItem(spec.key, JSON.stringify(row));
    } catch (_err) {
      // Ignore cache write failures (quota/private mode).
    }
  }

  function loadPart(index, url) {
    var spec = SESSION_CACHES[index];
    var cached = readSessionCache(spec);
    if (cached) return Promise.resolve(cached);
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error("search data failed");
      return r.json();
    }).then(function (payload) {
      if (!payload?.warning) writeSessionCache(spec, payload);
      return payload;
    });
  }

  function load() {
    if (cache) return Promise.resolve(cache);
    if (loading) return loading;
    loading = Promise.all([
      loadPart(0, "/api/politicians"),
      loadPart(1, "/api/promises?fields=compact")
    ]).then(function (parts) {
      var politicians = (parts[0] && parts[0].politicians) || [];
      var promises = (parts[1] && parts[1].promises) || [];
      var nameById = {};
      politicians.forEach(function (p) { nameById[p.id] = p.name; });
      var elections = {};
      promises.forEach(function (p) {
        if (p.election_title) elections[p.election_title] = p.election_date || "";
      });
      cache = {
        politicians: politicians,
        promises: promises,
        nameById: nameById,
        elections: Object.keys(elections).map(function (title) {
          return { title: title, date: elections[title] };
        })
      };
      return cache;
    }).catch(function () { loading = null; return null; });
    return loading;
  }

  function scoreLabel(p) {
    if (!p.evaluated_count) return "미평가";
    var v = Number(p.progress_rate);
    if (!isFinite(v)) return "미평가";
    if (v > 5) v = v / 20;
    return v.toFixed(2) + "/5점";
  }

  function render(q) {
    q = q.trim().toLowerCase();
    var sequence = ++renderSequence;
    if (!q) { box.hidden = true; box.innerHTML = ""; return Promise.resolve(false); }
    box.hidden = false;
    box.innerHTML = '<p class="site-search-empty">검색 중입니다…</p>';
    return load().then(function (data) {
      // Even a failed previous request must not overwrite a newer query
      // or results closed with Escape/outside click.
      if (sequence !== renderSequence || input.value.trim().toLowerCase() !== q || box.hidden) return false;
      if (!data) {
        box.innerHTML = '<p class="site-search-empty">검색 데이터를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.</p>';
        return false;
      }
      var pols = data.politicians.filter(function (p) {
        return [p.name, p.party, p.election_title, p.position]
          .join(" ").toLowerCase().indexOf(q) !== -1;
      }).slice(0, 5);
      var pledges = data.promises.filter(function (p) {
        return [p.promise_title, p.category, p.election_title, data.nameById[p.candidate_id]]
          .join(" ").toLowerCase().indexOf(q) !== -1;
      }).slice(0, 6);
      var elections = data.elections.filter(function (e) {
        return e.title.toLowerCase().indexOf(q) !== -1;
      }).slice(0, 3);

      if (!pols.length && !pledges.length && !elections.length) {
        box.innerHTML = '<p class="site-search-empty">“' + esc(input.value.trim()) + '” 검색 결과가 없습니다.</p>';
        return false;
      }
      var html = "";
      if (pols.length) {
        html += '<p class="site-search-group">정치인</p>' + pols.map(function (p) {
          var meta = [p.election_title, p.party, p.result].filter(Boolean).join(" · ");
          return '<a class="site-search-item" href="/politicians/' + encodeURIComponent(p.id) + '">' +
            "<strong>" + esc(p.name) + "</strong><span>" + esc(meta) + "</span></a>";
        }).join("");
      }
      if (pledges.length) {
        html += '<p class="site-search-group">공약</p>' + pledges.map(function (p) {
          var meta = [data.nameById[p.candidate_id], p.election_title, scoreLabel(p)]
            .filter(Boolean).join(" · ");
          return '<a class="site-search-item" href="/promises/' + encodeURIComponent(p.pledge_id) + '">' +
            "<strong>" + esc(p.promise_title) + "</strong><span>" + esc(meta) + "</span></a>";
        }).join("");
      }
      if (elections.length) {
        html += '<p class="site-search-group">선거</p>' + elections.map(function (e) {
          return '<a class="site-search-item" href="/elections">' +
            "<strong>" + esc(e.title) + "</strong><span>" + esc(e.date) + "</span></a>";
        }).join("");
      }
      box.innerHTML = html;
      return true;
    });
  }

  var timer = null;
  input.addEventListener("focus", function () { load(); if (input.value) render(input.value); });
  input.addEventListener("input", function () {
    clearTimeout(timer);
    ++renderSequence;
    // Do not leave old query links active while debounce is pending.
    if (!input.value.trim()) { box.hidden = true; box.innerHTML = ""; return; }
    box.hidden = false;
    box.innerHTML = '<p class="site-search-empty">검색 중입니다…</p>';
    timer = setTimeout(function () { render(input.value); }, 160);
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    clearTimeout(timer);
    var query = input.value.trim().toLowerCase();
    if (!query) return;
    render(query).then(function (rendered) {
      if (!rendered || box.hidden || input.value.trim().toLowerCase() !== query) return;
      var first = box.querySelector(".site-search-item");
      if (first) window.location.href = first.getAttribute("href");
    });
  });
  function closeResults() {
    clearTimeout(timer);
    ++renderSequence;
    box.hidden = true;
  }
  document.addEventListener("click", function (e) {
    if (!form.contains(e.target)) closeResults();
  });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeResults(); input.blur(); }
  });
})();
