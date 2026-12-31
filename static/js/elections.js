// 선거 확인: group progress-overview rows by election, newest first; candidates by ballot number.
(function () {
  var listEl = document.getElementById("electionsList");
  var msgEl = document.getElementById("electionsMessage");
  if (!listEl) return;
  var params = new URLSearchParams(window.location.search);
  var requestedElection = params.get("election") || "";
  var scope = requestedElection ? (params.get("type") || "대통령") : "대통령";
  var scrolledToTarget = false;
  if (scope !== "대통령") {
    var intro = document.getElementById("electionsIntro");
    if (intro) intro.textContent = "선거를 최신순으로 나열했습니다. 선거를 누르면 후보와 공약을 확인할 수 있습니다.";
  }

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
        var an = Number(a.candidate_number), bn = Number(b.candidate_number);
        var aHas = Number.isFinite(an) && an > 0, bHas = Number.isFinite(bn) && bn > 0;
        if (aHas !== bHas) return aHas ? -1 : 1;
        if (aHas && an !== bn) return an - bn;
        return String(a.candidate_name || "").localeCompare(String(b.candidate_name || ""), "ko");
      });
      return { head: cands[0], cands: cands };
    }).sort(function (a, b) {
      return String(b.head.election_date || "").localeCompare(String(a.head.election_date || ""));
    });

    listEl.innerHTML = elections.map(function (e, idx) {
      var winners = e.cands.filter(isWinner);
      var winner = winners[0];
      // 이행 평가는 당선인 공약 항목을 대상으로 한다. 후보 전체 분모(낙선·사퇴 포함)를
      // 보여주면 평가가 덜 끝난 것처럼 보이므로 당선인 기준 평가 항목 수를 우선 표기한다.
      var evaluated = e.cands.reduce(function (n, r) { return n + Number(r.evaluated_count || 0); }, 0);
      var target = e.cands.reduce(function (n, r) { return n + Number(r.target_count || 0); }, 0);
      var winnerEvaluated = winners.reduce(function (n, r) { return n + Number(r.evaluated_count || 0); }, 0);
      var winnerTarget = winners.reduce(function (n, r) { return n + Number(r.target_count || 0); }, 0);
      var evalText = winner && winnerTarget > 0
        ? "당선인 공약 평가 " + winnerEvaluated + "/" + winnerTarget + "개 항목"
        : (target > 0 ? "평가 " + evaluated + "/" + target + "개 항목" : "공약 기록 없음");
      var candHtml = e.cands.map(function (r) {
        var href = "/politicians/" + encodeURIComponent(r.candidate_id) + "?ce=" + encodeURIComponent(r.candidate_election_id);
        var num = Number(r.candidate_number);
        var numText = Number.isFinite(num) && num > 0 ? "기호 " + num + "번 " : "";
        return '<li><a class="elections-candidate" href="' + href + '">' +
          '<span class="elections-name">' + esc(numText + (r.candidate_name || "")) + "</span>" +
          (isWinner(r) ? '<span class="elections-winner">당선</span>' : '<span class="elections-meta">' + esc(r.result || "") + "</span>") +
          '<span class="elections-meta">' + esc(r.party || "") + "</span>" +
          '<span class="elections-score">' + esc(scoreText(r)) + "</span></a></li>";
      }).join("");
      var electionId = String(e.head.election_id);
      var open = requestedElection === electionId;
      return '<li class="elections-item" id="election-' + esc(electionId) + '">' +
        '<button type="button" class="elections-toggle" aria-expanded="' + open + '" data-election-toggle="' + idx + '">' +
        '<span class="elections-title">' + esc(e.head.election_title) + "</span>" +
        '<span class="elections-meta">' + esc(e.head.election_date || "") + "</span>" +
        (winner ? '<span class="elections-winner">당선 ' +
          (winners.length > 1 ? winners.length + "명" : esc(winner.candidate_name)) + "</span>" : "") +
        '<span class="elections-meta">후보 ' + e.cands.length + "명 · " + evalText + "</span>" +
        "</button>" +
        '<ol class="elections-candidates"' + (open ? "" : " hidden") + ">" + candHtml + "</ol></li>";
    }).join("");

    listEl.querySelectorAll("[data-election-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var panel = btn.nextElementSibling;
        var open = panel.hidden;
        panel.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
      });
    });
    var target = requestedElection ? document.getElementById("election-" + requestedElection) : null;
    if (target && !scrolledToTarget) {
      scrolledToTarget = true;
      if (typeof target.scrollIntoView === "function") target.scrollIntoView({block: "start"});
    }
    if (msgEl) msgEl.textContent = requestedElection && !target
      ? "해당 선거를 현재 공개 목록에서 찾을 수 없습니다." : "";
  }

  function load() {
    var cached = window.CandoraOverview.read(scope);
    if (cached) {
      render(cached.rows);
      if (cached.isFresh) return;
    }
    window.CandoraOverview.fetchAll(scope)
      .then(function (data) { render(Array.isArray(data.rows) ? data.rows : []); })
      .catch(function () {
        if (!listEl.querySelector(".elections-item")) {
          msgEl.textContent = "선거 목록을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.";
        }
      });
  }
  load();
})();
