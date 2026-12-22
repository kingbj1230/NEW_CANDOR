// 선거 확인: group progress-overview rows by election, oldest first.
(function () {
  var listEl = document.getElementById("electionsList");
  var msgEl = document.getElementById("electionsMessage");
  if (!listEl) return;

  function esc(v) {
    return String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function isWinner(row) { return String(row.result || "").includes("당선"); }
  function hasEval(row) { return Number(row.evaluated_count || 0) > 0 && row.avg_progress != null; }
  function scoreText(row) {
    return hasEval(row) ? Number(row.avg_progress).toFixed(2).replace(/0$/, "") + "/5점" : "미평가";
  }

  function render(rows) {
    var byElection = new Map();
    rows.forEach(function (row) {
      var key = String(row.election_id);
      if (!byElection.has(key)) byElection.set(key, []);
      byElection.get(key).push(row);
    });
    var elections = Array.from(byElection.values()).map(function (cands) {
      cands.sort(function (a, b) {
        if (isWinner(a) !== isWinner(b)) return isWinner(a) ? -1 : 1;
        return String(a.candidate_name || "").localeCompare(String(b.candidate_name || ""), "ko");
      });
      return { head: cands[0], cands: cands };
    }).sort(function (a, b) {
      return String(a.head.election_date || "").localeCompare(String(b.head.election_date || ""));
    });

    listEl.innerHTML = elections.map(function (e, idx) {
      var winner = e.cands.find(isWinner);
      var evaluated = e.cands.reduce(function (n, r) { return n + Number(r.evaluated_count || 0); }, 0);
      var target = e.cands.reduce(function (n, r) { return n + Number(r.target_count || 0); }, 0);
      var evalText = target > 0 ? "평가 " + evaluated + "/" + target + "개 항목" : "공약 기록 없음";
      var candHtml = e.cands.map(function (r) {
        var href = "/politicians/" + encodeURIComponent(r.candidate_id) + "?ce=" + encodeURIComponent(r.candidate_election_id);
        return '<li><a class="elections-candidate" href="' + href + '">' +
          '<span class="elections-name">' + esc(r.candidate_name) + "</span>" +
          (isWinner(r) ? '<span class="elections-winner">당선</span>' : '<span class="elections-meta">' + esc(r.result || "") + "</span>") +
          '<span class="elections-meta">' + esc(r.party || "") + "</span>" +
          '<span class="elections-score">' + esc(scoreText(r)) + "</span></a></li>";
      }).join("");
      return '<li class="elections-item">' +
        '<button type="button" class="elections-toggle" aria-expanded="false" data-election-toggle="' + idx + '">' +
        '<span class="elections-title">' + esc(e.head.election_title) + "</span>" +
        '<span class="elections-meta">' + esc(e.head.election_date || "") + "</span>" +
        (winner ? '<span class="elections-winner">당선 ' + esc(winner.candidate_name) + "</span>" : "") +
        '<span class="elections-meta">후보 ' + e.cands.length + "명 · " + evalText + "</span>" +
        "</button>" +
        '<ol class="elections-candidates" hidden>' + candHtml + "</ol></li>";
    }).join("");

    listEl.querySelectorAll("[data-election-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var panel = btn.nextElementSibling;
        var open = panel.hidden;
        panel.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
      });
    });
  }

  function load() {
    try {
      var raw = sessionStorage.getItem("progress_overview_cache_v20261221");
      if (raw) {
        var cached = JSON.parse(raw);
        if (Array.isArray(cached?.rows) && cached.rows.length) render(cached.rows);
      }
    } catch (_e) {}
    fetch("/api/progress-overview?limit=200&offset=0", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
      .then(function (data) { render(Array.isArray(data.rows) ? data.rows : []); })
      .catch(function () {
        if (!listEl.querySelector(".elections-item")) {
          msgEl.textContent = "선거 목록을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.";
        }
      });
  }
  load();
})();
