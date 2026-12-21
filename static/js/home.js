// Candora home (redesign phase B).
//
// No /api/overview exists yet, so the home composes the existing public
// APIs: /api/progress-overview (ranking + evaluation progress),
// /api/politicians (politician count), /api/promises (pledge count +
// topic entry). Every number on the page comes from those responses;
// nothing is hard-coded.
//
// Performance: progress-overview can take 17-21s on a server cache miss,
// so the home paints from the same sessionStorage caches the list pages
// use (shared keys, so menu prefetch warms the home and vice versa) and
// refreshes in the background when the cache is stale.
(function () {
  "use strict";

  var FRESH_MS = 90 * 1000;
  var STALE_MS = 10 * 60 * 1000;

  var SOURCES = {
    progress: {
      api: "/api/progress-overview?limit=200&offset=0",
      cacheKey: "progress_overview_cache_v20261221",
      pick: function (payload) {
        return { rows: Array.isArray(payload?.rows) ? payload.rows : [] };
      },
    },
    politicians: {
      api: "/api/politicians",
      cacheKey: "politician_list_cache_v20261221",
      pick: function (payload) {
        return { politicians: Array.isArray(payload?.politicians) ? payload.politicians : [] };
      },
    },
    promises: {
      api: "/api/promises",
      cacheKey: "promise_cards_cache_v20260325",
      pick: function (payload) {
        return {
          candidates: Array.isArray(payload?.candidates) ? payload.candidates : [],
          promises: Array.isArray(payload?.promises) ? payload.promises : [],
        };
      },
    },
  };

  // Topic groups are a UI mapping over the existing (overlapping) field
  // categories; the taxonomy consolidation itself is a data-side task.
  // `search` is the keyword handed to the promise list.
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

  var state = { progress: null, politicians: null, promises: null };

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
    return String(parseFloat(num.toFixed(3)));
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

  function setMetric(name, text) {
    var el = document.querySelector('[data-metric="' + name + '"]');
    if (el) el.textContent = text;
  }

  function isAssemblyType(electionType) {
    var type = String(electionType || "");
    return type.indexOf("국회") !== -1 || type.indexOf("총선") !== -1;
  }

  function renderRanking(containerId, noteId, rows, officeLabel) {
    var container = document.getElementById(containerId);
    var note = document.getElementById(noteId);
    if (!container) return;
    var winners = rows.filter(function (row) {
      return String(row?.result || "") === "당선";
    });
    var evaluated = winners
      .filter(function (row) {
        return Number(row?.evaluated_count || 0) > 0 && row?.avg_progress != null;
      })
      .sort(function (a, b) {
        return Number(b.avg_progress) - Number(a.avg_progress);
      });
    if (!evaluated.length) {
      container.innerHTML =
        '<p class="home-empty">아직 평가가 완료된 ' + escapeHtml(officeLabel) + " 임기가 없습니다.</p>";
    } else {
      container.innerHTML = evaluated
        .map(function (row, index) {
          var score = Number(row.avg_progress);
          var width = Math.max(0, Math.min(100, (score / 5) * 100));
          var detailUrl = "/politicians/" + encodeURIComponent(String(row.candidate_id || ""));
          return (
            '<a class="home-rank-row" href="' + detailUrl + '">' +
            '<span class="home-rank-no">' + (index + 1) + "</span>" +
            '<span class="home-rank-main">' +
            '<span class="home-rank-name">' + escapeHtml(row.candidate_name) + "</span>" +
            '<span class="home-rank-sub">' +
            escapeHtml(row.election_title) +
            (row.party ? " · " + escapeHtml(row.party) : "") +
            " · 평가 " + Number(row.evaluated_count || 0).toLocaleString("ko-KR") +
            "/" + Number(row.target_count || 0).toLocaleString("ko-KR") + "개 항목" +
            "</span>" +
            '<span class="home-rank-bar" aria-hidden="true"><span style="width:' + width.toFixed(1) + '%"></span></span>' +
            "</span>" +
            '<span class="home-rank-score">' + formatScore(score) + "<small>/5점</small></span>" +
            "</a>"
          );
        })
        .join("");
    }
    if (note) {
      var unevaluated = winners.length - evaluated.length;
      note.textContent =
        "당선 임기 " + winners.length.toLocaleString("ko-KR") + "건 중 평가 표시 " +
        evaluated.length.toLocaleString("ko-KR") + "건" +
        (unevaluated > 0 ? " · 나머지 " + unevaluated.toLocaleString("ko-KR") + "건은 미평가입니다." : ".");
    }
  }

  function renderProgress(data) {
    var rows = Array.isArray(data?.rows) ? data.rows : [];
    var presidentRows = rows.filter(function (row) {
      return !isAssemblyType(row?.election_type);
    });
    var assemblyRows = rows.filter(function (row) {
      return isAssemblyType(row?.election_type);
    });

    renderRanking("homePresidentRanking", "homePresidentRankingNote", presidentRows, "대통령");

    var assemblySection = document.querySelector('[data-office-section="국회의원"]');
    if (assemblySection && assemblyRows.length) {
      assemblySection.hidden = false;
      renderRanking("homeAssemblyRanking", "homeAssemblyRankingNote", assemblyRows, "국회의원");
    }

    var elections = new Set(rows.map(function (row) { return String(row?.election_id || ""); }));
    elections.delete("");
    setMetric("elections", elections.size.toLocaleString("ko-KR") + "개");

    var evaluatedSum = rows.reduce(function (sum, row) { return sum + Number(row?.evaluated_count || 0); }, 0);
    var targetSum = rows.reduce(function (sum, row) { return sum + Number(row?.target_count || 0); }, 0);
    setMetric(
      "evaluated",
      evaluatedSum.toLocaleString("ko-KR") + " / " + targetSum.toLocaleString("ko-KR") + "개"
    );

    renderTracking(presidentRows);
  }

  function renderTracking(presidentRows) {
    var container = document.getElementById("homeTracking");
    if (!container) return;
    var winners = presidentRows
      .filter(function (row) { return String(row?.result || "") === "당선"; })
      .sort(function (a, b) {
        return String(b.election_date || "").localeCompare(String(a.election_date || ""));
      });
    var latest = winners[0];
    if (!latest) {
      container.innerHTML = '<p class="home-empty">최근 선거 당선자 정보를 불러오지 못했습니다.</p>';
      return;
    }
    var promises = Array.isArray(state.promises?.promises) ? state.promises.promises : null;
    var pledgeCount = promises
      ? promises.filter(function (row) {
          return String(row?.candidate_election_id || "") === String(latest.candidate_election_id || "");
        }).length
      : null;
    var evaluated = Number(latest.evaluated_count || 0);
    var target = Number(latest.target_count || 0);
    var statusText =
      evaluated > 0 && latest.avg_progress != null
        ? "평균 " + formatScore(latest.avg_progress) + "/5점 · 평가 " +
          evaluated.toLocaleString("ko-KR") + "/" + target.toLocaleString("ko-KR") + "개 항목"
        : "미평가 · 평가가 진행되면 이곳에 점수가 표시됩니다";
    container.innerHTML =
      '<a class="home-tracking-card" href="/politicians/' +
      encodeURIComponent(String(latest.candidate_id || "")) + '">' +
      '<span class="home-tracking-main">' +
      '<span class="home-tracking-name">' + escapeHtml(latest.candidate_name) + "</span>" +
      '<span class="home-tracking-sub">' +
      escapeHtml(latest.election_title) +
      (latest.party ? " · " + escapeHtml(latest.party) : "") +
      (latest.election_date ? " · " + escapeHtml(latest.election_date) : "") +
      "</span>" +
      '<span class="home-tracking-status">' + escapeHtml(statusText) + "</span>" +
      "</span>" +
      '<span class="home-tracking-count">' +
      (pledgeCount == null
        ? '<span class="home-skeleton" aria-hidden="true"></span>'
        : "<strong>" + pledgeCount.toLocaleString("ko-KR") + "건</strong><small>등록 공약</small>") +
      "</span>" +
      "</a>";
  }

  function renderTopics(promises) {
    var container = document.getElementById("homeTopics");
    if (!container) return;
    var counts = TOPIC_GROUPS.map(function (group) {
      var count = promises.filter(function (row) {
        var category = String(row?.category || "");
        return group.keywords.some(function (keyword) {
          return category.indexOf(keyword) !== -1;
        });
      }).length;
      return { label: group.label, search: group.search, count: count };
    })
      .filter(function (group) { return group.count > 0; })
      .sort(function (a, b) { return b.count - a.count; })
      .slice(0, 8);
    if (!counts.length) {
      container.innerHTML = '<p class="home-empty">주제별 공약 수를 불러오지 못했습니다.</p>';
      return;
    }
    container.innerHTML = counts
      .map(function (group) {
        return (
          '<a class="home-topic" href="/promises" data-home-topic="' + escapeHtml(group.search) + '">' +
          "<span>" + escapeHtml(group.label) + "</span>" +
          "<strong>" + group.count.toLocaleString("ko-KR") + "건</strong>" +
          "</a>"
        );
      })
      .join("");
  }

  function bindTopicLinks() {
    document.addEventListener("click", function (event) {
      var link = event.target.closest?.("[data-home-topic]");
      if (!link) return;
      try {
        sessionStorage.setItem(
          "promise_list_state_v1",
          JSON.stringify({
            keyword: link.getAttribute("data-home-topic") || "",
            candidateId: "",
            electionId: "",
            category: "",
            sort: "recent",
            scrollY: 0,
            savedAt: Date.now(),
          })
        );
      } catch (_err) {
        // Storage failure just means the list opens unfiltered.
      }
    });
  }

  function init() {
    if (!document.getElementById("homeMetrics")) return;
    bindTopicLinks();

    loadSource("progress", function (data) {
      state.progress = data;
      if (data) {
        renderProgress(data);
      } else {
        setMetric("elections", "-");
        setMetric("evaluated", "-");
        var ranking = document.getElementById("homePresidentRanking");
        if (ranking) {
          ranking.innerHTML =
            '<p class="home-empty">이행 점수를 불러오지 못했습니다. <a href="/progress">이행현황</a>에서 확인해 주세요.</p>';
        }
        renderTracking([]);
      }
    });

    loadSource("politicians", function (data) {
      state.politicians = data;
      var rows = Array.isArray(data?.politicians) ? data.politicians : null;
      setMetric("politicians", rows ? rows.length.toLocaleString("ko-KR") + "명" : "-");
    });

    loadSource("promises", function (data) {
      state.promises = data;
      var rows = Array.isArray(data?.promises) ? data.promises : null;
      setMetric("promises", rows ? rows.length.toLocaleString("ko-KR") + "건" : "-");
      if (rows) {
        renderTopics(rows);
        if (state.progress) renderProgress(state.progress);
      } else {
        var topics = document.getElementById("homeTopics");
        if (topics) topics.innerHTML = '<p class="home-empty">주제별 공약 수를 불러오지 못했습니다.</p>';
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
