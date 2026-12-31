/* Candora pledge detail page (/promises/<pledge_id>).
   Shareable per-pledge URL backed by the public single-pledge API
   (GET /api/promises/<pledge_id>, PR #49). Unevaluated pledges are
   distinguished by evaluated_count, never by progress_rate == 0. */
(function () {
  "use strict";

  var shell = document.querySelector(".pledge-detail-shell");
  var article = document.getElementById("pledgeDetailArticle");
  var message = document.getElementById("pledgeDetailMessage");
  if (!shell || !article) return;
  var pledgeId = String(shell.getAttribute("data-pledge-id") || "").trim();

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function safeUrl(value) {
    var raw = String(value || "").trim();
    if (!raw) return "";
    try {
      var parsed = new URL(raw, window.location.origin);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.href;
    } catch (e) { /* fall through */ }
    return "";
  }

  function scoreText(value) {
    // Leaf node progress_rate is stored as a percentage (0-100, e.g. 70),
    // while the pledge summary progress_rate is already the 0-5 average
    // (e.g. 3.75). Normalize both to the 0-5 scale, matching
    // politicianDetail.js toScoreValue: values above 5 are percentages.
    var n = Number(value);
    if (!Number.isFinite(n)) return "-";
    var score = n > 5 ? n / 20 : n;
    score = Math.max(0, Math.min(5, score));
    return score.toFixed(2).replace(/0$/, "");
  }

  function setMeta(title, description) {
    document.title = "Candora " + title;
    var pairs = [
      ['meta[name="description"]', description],
      ['meta[property="og:title"]', "Candora " + title],
      ['meta[property="og:description"]', description],
      ['meta[name="twitter:title"]', "Candora " + title],
      ['meta[name="twitter:description"]', description]
    ];
    pairs.forEach(function (pair) {
      var el = document.querySelector(pair[0]);
      if (el) el.setAttribute("content", pair[1]);
    });
  }

  function collectLeaves(nodes, trail, out) {
    (nodes || []).forEach(function (node) {
      var children = Array.isArray(node.children) ? node.children : [];
      var label = String(node.text || node.name || "").trim();
      if (children.length) {
        collectLeaves(children, label ? trail.concat(label) : trail, out);
      } else if (label) {
        out.push({ node: node, trail: trail });
      }
    });
    return out;
  }

  function sourceDate(value) {
    var text = String(value || "").trim();
    var match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!match) return text;
    return match[1] + ". " + Number(match[2]) + ". " + Number(match[3]) + ".";
  }

  function sourceItems(sources) {
    return (sources || []).map(function (row) {
      if (!row || typeof row !== "object") return "";
      // progress_sources rows nest the source metadata under `.source`
      // (same shape the politician detail page reads); older flat rows keep
      // title/url at the top level.
      var src = row.source && typeof row.source === "object" ? row.source : row;
      var title = String(src.title || src.name || src.source_title || row.title || "").trim();
      var url = safeUrl(src.url || src.source_url || src.link || row.url);
      var quoted = String(row.quoted_text || src.quoted_text || "").trim();
      var publisher = String(src.publisher || "").trim();
      var sourceType = String(src.source_type || "").trim();
      var publishedAt = sourceDate(src.published_at || "");
      if (!title && !url) return "";
      var label = title || url;
      var link = url
        ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(label) + "</a>"
        : esc(label) + " (원문 링크 없음)";
      var metaParts = [sourceType, publisher, publishedAt].filter(Boolean);
      var meta = metaParts.length
        ? '<span class="pledge-detail-source-meta">' + esc(metaParts.join(" · ")) + "</span>"
        : "";
      return "<li>" + link + meta + (quoted ? '<blockquote>' + esc(quoted) + "</blockquote>" : "") + "</li>";
    }).filter(Boolean).join("");
  }

  function leafHtml(entry, termEnd) {
    var node = entry.node;
    var evaluated = node.progress_rate !== null && node.progress_rate !== undefined && node.progress_rate !== "";
    var normalized = evaluated ? Number(node.progress_rate) : null;
    if (normalized > 5) normalized /= 20;
    var endedLabel = window.CandoraTermStatus ? window.CandoraTermStatus.endedScoreLabel(normalized, evaluated, termEnd) : "";
    var score = evaluated
      ? '<strong class="pledge-detail-leaf-score">' + esc(scoreText(node.progress_rate)) + "/5점" + (endedLabel ? " · " + esc(endedLabel) : "") + "</strong>"
      : '<strong class="pledge-detail-leaf-score is-unevaluated">미평가</strong>';
    var reason = String(node.progress_reason || "").trim();
    var sources = sourceItems(node.progress_sources || node.sources);
    var trail = entry.trail.length
      ? '<p class="pledge-detail-leaf-trail">' + esc(entry.trail.join(" › ")) + "</p>" : "";
    var sourceBlock = "";
    if (sources) {
      sourceBlock = '<ul class="pledge-detail-sources">' + sources + "</ul>";
    } else if (evaluated) {
      sourceBlock = '<p class="pledge-detail-source-warning">평가 근거 출처가 아직 연결되지 않은 항목입니다.</p>';
    }
    return '<li class="pledge-detail-leaf">' + trail +
      '<div class="pledge-detail-leaf-head"><span>' + esc(node.text || node.name || "") + "</span>" + score + "</div>" +
      (reason ? '<p class="pledge-detail-leaf-reason">' + esc(reason) + "</p>" : "") +
      sourceBlock + "</li>";
  }

  function render(pledge) {
    var evaluatedCount = Number(pledge.evaluated_count) || 0;
    var targetCount = Number(pledge.target_count) || 0;
    var evaluated = evaluatedCount > 0;
    var title = String(pledge.title || "제목 없음");
    var candidate = String(pledge.candidate_name || "정치인 정보 없음");
    var election = String(pledge.election_title || "");
    var metaLine = [candidate, election, pledge.party, pledge.result, pledge.district]
      .map(function (v) { return String(v || "").trim(); }).filter(Boolean).join(" · ");
    var endedLabel = window.CandoraTermStatus ? window.CandoraTermStatus.endedScoreLabel(pledge.progress_rate, evaluated, pledge.term_end) : "";
    var scoreLabel = evaluated ? scoreText(pledge.progress_rate) + "/5점" : "미평가";
    var description = candidate + " " + election + " 공약 「" + title + "」 이행 점수 " +
      (evaluated ? scoreLabel + " (평가 " + evaluatedCount + "/" + targetCount + "개 항목)" : "미평가 (0점과 다릅니다)") +
      ". 세부 항목별 점수와 평가 근거 출처를 확인하세요.";
    setMeta(title + " · " + candidate, description);

    var leaves = collectLeaves(pledge.goals || [], [], []);
    var pledgeSources = sourceItems(pledge.sources);
    var rawText = String(pledge.raw_text || "").trim();
    var politicianUrl = pledge.candidate_id
      ? "/politicians/" + encodeURIComponent(pledge.candidate_id) +
        (pledge.candidate_election_id ? "?ce=" + encodeURIComponent(pledge.candidate_election_id) + "&pledge=" + encodeURIComponent(pledgeId) : "")
      : "/politicians";

    article.innerHTML =
      '<header class="pledge-detail-head">' +
        '<p class="pledge-detail-kicker">' + esc(pledge.category || "미분류") + "</p>" +
        "<h1>" + esc(title) + "</h1>" +
        '<p class="pledge-detail-meta">' + esc(metaLine) + "</p>" +
        '<div class="pledge-detail-actions">' +
          '<button type="button" class="pledge-detail-copy" id="pledgeDetailCopy">링크 복사</button>' +
          (navigator.share ? '<button type="button" class="pledge-detail-copy" id="pledgeDetailShare">공유하기</button>' : "") +
          '<a class="pledge-detail-back" href="' + esc(politicianUrl) + '">' + esc(candidate) + " 상세에서 보기</a>" +
        "</div>" +
      "</header>" +
      '<div class="pledge-detail-grid">' +
        '<div class="pledge-detail-main">' +
          (rawText ? '<section class="pledge-detail-section"><h2>공약 내용</h2><div class="pledge-detail-raw">' + esc(rawText) + "</div></section>" : "") +
          '<section class="pledge-detail-section"><h2>세부 항목별 점수</h2>' +
            (leaves.length
              ? '<ul class="pledge-detail-leaves">' + leaves.map(function (entry) { return leafHtml(entry, pledge.term_end); }).join("") + "</ul>"
              : '<p class="pledge-detail-empty">등록된 세부 항목이 없습니다.</p>') +
          "</section>" +
          (pledgeSources
            ? '<section class="pledge-detail-section"><h2>공약 출처</h2><ul class="pledge-detail-sources">' + pledgeSources + "</ul></section>"
            : "") +
        "</div>" +
        '<aside class="pledge-detail-scorebox" aria-label="이행 점수 요약">' +
          '<p class="pledge-detail-scorebox-label">이행 점수</p>' +
          '<p class="pledge-detail-scorebox-value' + (evaluated ? "" : " is-unevaluated") + '">' + esc(scoreLabel) + "</p>" +
          (endedLabel && endedLabel !== "미평가" ? '<p class="pledge-detail-scorebox-note">이행 상태 · ' + esc(endedLabel) + "</p>" : "") +
          '<p class="pledge-detail-scorebox-note">' +
            (evaluated
              ? "평가 대상 " + targetCount + "개 중 " + evaluatedCount + "개 평가. 법률소비자연맹 방식 0~5점 단일 점수를 세부 이행항목별로 매긴 평균입니다."
              : "아직 평가되지 않은 공약입니다. 0점과 다릅니다. 평가 대상 " + targetCount + "개 항목.") +
          "</p>" +
          '<p class="pledge-detail-scorebox-note"><a href="/static/pages/about.html#evaluation-criteria">평가 기준 보기</a></p>' +
        "</aside>" +
      "</div>";

    var shareBtn = document.getElementById("pledgeDetailShare");
    if (shareBtn) {
      shareBtn.addEventListener("click", function () {
        navigator.share({ title: document.title, text: description, url: window.location.href })
          .catch(function () { /* user cancelled */ });
      });
    }
    var copyBtn = document.getElementById("pledgeDetailCopy");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        var url = window.location.href;
        function done() { copyBtn.textContent = "링크 복사됨"; }
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(done, function () { window.prompt("공약 링크를 복사하세요.", url); });
        } else {
          window.prompt("공약 링크를 복사하세요.", url);
        }
      });
    }
  }

  function fail(text) {
    article.innerHTML = '<p class="pledge-detail-empty">' + esc(text) + '</p>' +
      '<p><a href="/promises">공약 탐색으로 돌아가기</a> · <a href="/elections">선거 확인</a></p>';
  }

  if (!pledgeId) { fail("공약 주소가 올바르지 않습니다."); return; }
  fetch("/api/promises/" + encodeURIComponent(pledgeId) + "?history=latest", { credentials: "same-origin" })
    .then(function (res) {
      if (res.status === 404) { fail("공약을 찾을 수 없습니다. 삭제되었거나 비공개 처리된 공약일 수 있습니다."); return null; }
      if (!res.ok) throw new Error("load failed");
      return res.json();
    })
    .then(function (data) {
      if (!data) return;
      if (!data.pledge) { fail("공약 정보를 불러오지 못했습니다."); return; }
      render(data.pledge);
    })
    .catch(function () {
      if (message) message.textContent = "";
      fail("공약 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
    });
})();
