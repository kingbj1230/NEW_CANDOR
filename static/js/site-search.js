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

  function visibility() {
    var ctx = window.APP_CONTEXT || {};
    var variant = String(ctx.overviewVisibility || "");
    // Never use the older shared list caches: they do not carry the
    // visibility/role of the response. A logout or release switch must
    // not make a previous admin/non-public result appear in search.
    if (!variant || (variant === "admin") !== Boolean(ctx.isAdmin)) return "";
    return variant;
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  var SESSION_CACHES = [
    { key: "site_search_politicians_v20261231", field: "politicians" },
    { key: "site_search_promises_v20261231", field: "promises" }
  ];
  var SESSION_STALE_MS = 10 * 60 * 1000;

  function cacheKey(spec, variant) {
    return spec.key + ":" + encodeURIComponent(variant);
  }

  function readSessionCache(spec, variant) {
    if (!variant) return null;
    try {
      var raw = sessionStorage.getItem(cacheKey(spec, variant));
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

  function writeSessionCache(spec, payload, variant) {
    if (!variant) return;
    try {
      var row = {};
      row[spec.field] = Array.isArray(payload?.[spec.field]) ? payload[spec.field] : [];
      if (spec.field === "promises") {
        row.candidates = Array.isArray(payload?.candidates) ? payload.candidates : [];
      }
      row.savedAt = Date.now();
      sessionStorage.setItem(cacheKey(spec, variant), JSON.stringify(row));
    } catch (_err) {
      // Ignore cache write failures (quota/private mode).
    }
  }

  function loadPart(index, url, variant) {
    var spec = SESSION_CACHES[index];
    var cached = readSessionCache(spec, variant);
    if (cached) return Promise.resolve(cached);
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error("search data failed");
      return r.json();
    }).then(function (payload) {
      if (variant !== visibility()) throw new Error("search visibility changed");
      if (!payload?.warning) writeSessionCache(spec, payload, variant);
      return payload;
    });
  }

  function load() {
    var variant = visibility();
    if (cache && cache.variant === variant) return Promise.resolve(cache);
    if (loading && loading.variant === variant) return loading.promise;
    var job = {variant: variant};
    job.promise = Promise.all([
      loadPart(0, "/api/politicians", variant),
      loadPart(1, "/api/promises?fields=compact", variant)
    ]).then(function (parts) {
      if (variant !== visibility()) return null;
      var politicians = (parts[0] && parts[0].politicians) || [];
      var promises = (parts[1] && parts[1].promises) || [];
      var nameById = {};
      var elections = new Map();
      politicians.forEach(function (p) {
        nameById[p.id] = p.name;
        (p.search_election_history || []).forEach(function (e) {
          if (e.election_id != null && e.election_title) {
            elections.set(String(e.election_id), e);
          }
        });
      });
      cache = {
        variant: variant,
        politicians: politicians,
        promises: promises,
        nameById: nameById,
        elections: Array.from(elections.values()).sort(function (a, b) {
          return String(b.election_date || "").localeCompare(String(a.election_date || ""));
        })
      };
      return cache;
    }).catch(function () { return null; }).finally(function () {
      if (loading === job) loading = null;
    });
    loading = job;
    return job.promise;
  }

  function searchMatch(values, q) {
    var haystack = values.join(" ").toLowerCase();
    return q.split(/\s+/).every(function (word) { return haystack.indexOf(word) !== -1; });
  }

  function politicianMatch(p, q) {
    var rep = p.representative_election?.candidate_election_id != null
      ? p.representative_election : p;
    var matches = function (e) {
      return searchMatch([p.name, p.position, e.election_title, e.party, e.result], q);
    };
    // A name-only (or representative-term) match keeps the usual elected
    // representative. A specific historical election/party match opens THAT
    // candidate-election section, so the text and destination always agree.
    var election = matches(rep) ? rep : (p.search_election_history || []).find(matches);
    return election ? {politician: p, election: election} : null;
  }

  function politicianHref(match) {
    var id = match.election.candidate_election_id;
    return "/politicians/" + encodeURIComponent(match.politician.id) +
      (id == null ? "" : "?ce=" + encodeURIComponent(id));
  }

  function electionHref(e) {
    return "/elections?election=" + encodeURIComponent(e.election_id) +
      (e.election_type && e.election_type !== "대통령" ? "&type=" + encodeURIComponent(e.election_type) : "");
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
      var pols = data.politicians.map(function (p) {
        return politicianMatch(p, q);
      }).filter(Boolean).slice(0, 5);
      var pledges = data.promises.filter(function (p) {
        return [p.promise_title, p.category, p.election_title, data.nameById[p.candidate_id]]
          .join(" ").toLowerCase().indexOf(q) !== -1;
      }).slice(0, 6);
      var elections = data.elections.filter(function (e) {
        return searchMatch([e.election_title], q);
      }).slice(0, 3);

      if (!pols.length && !pledges.length && !elections.length) {
        box.innerHTML = '<p class="site-search-empty">“' + esc(input.value.trim()) + '” 검색 결과가 없습니다.</p>';
        return false;
      }
      function electionResults() {
        if (!elections.length) return "";
        return '<p class="site-search-group">선거</p>' + elections.map(function (e) {
          return '<a class="site-search-item" href="' + esc(electionHref(e)) + '">' +
            "<strong>" + esc(e.election_title) + "</strong><span>" + esc(e.election_date) + "</span></a>";
        }).join("");
      }
      // Exact election-title searches should navigate to that contest on
      // Enter, rather than an arbitrary politician from it.
      var electionFirst = elections.some(function (e) {
        return String(e.election_title).toLowerCase() === q;
      });
      var html = electionFirst ? electionResults() : "";
      if (pols.length) {
        html += '<p class="site-search-group">정치인</p>' + pols.map(function (match) {
          var e = match.election;
          var meta = [e.election_title, e.party, e.result].filter(Boolean).join(" · ");
          return '<a class="site-search-item" href="' + esc(politicianHref(match)) + '">' +
            "<strong>" + esc(match.politician.name) + "</strong><span>" + esc(meta) + "</span></a>";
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
      if (!electionFirst) html += electionResults();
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
