const messageEl = document.getElementById("progressOverviewMessage");
const loadingEl = document.getElementById("progressOverviewLoading");
const loadingTextEl = document.getElementById("progressOverviewLoadingText");

const electionTypeSelect = document.getElementById("overviewElectionType");
const keywordInput = document.getElementById("overviewKeyword");
const refreshBtn = document.getElementById("overviewRefreshBtn");
const sortSelect = document.getElementById("overviewSort");
const scopeSelect = document.getElementById("overviewScope");
const summaryEl = document.getElementById("overviewSummary");

const listEl = document.getElementById("overviewList");
const countLabelEl = document.getElementById("overviewCountLabel");

let loadingCount = 0;
let overviewRows = [];
let overviewFetchPromise = null;
const OVERVIEW_FETCH_LIMIT = 200;
const OVERVIEW_CACHE_KEY = "progress_overview_cache_v20261221";
const OVERVIEW_CACHE_TTL_MS = 90 * 1000;
// A slightly stale overview is still useful for first paint while the
// network refresh runs; older than this we fall back to skeleton + network.
// /api/progress-overview can take 17-21s on a server cache miss, so a
// revisit should never sit on a blank list when we already have rows.
const OVERVIEW_CACHE_STALE_MS = 10 * 60 * 1000;

function setMessage(text, type = "info") {
  if (!messageEl) return;
  messageEl.className = `progress-overview-message ${type}`;
  messageEl.textContent = text;
}

function setLoading(isLoading, text = "처리 중입니다...") {
  if (!loadingEl) return;
  if (isLoading) {
    loadingCount += 1;
    if (loadingTextEl) loadingTextEl.textContent = text;
    loadingEl.hidden = false;
    return;
  }
  loadingCount = Math.max(0, loadingCount - 1);
  if (loadingCount === 0) loadingEl.hidden = true;
}

function readOverviewCache() {
  try {
    const raw = sessionStorage.getItem(OVERVIEW_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const savedAt = Number(parsed?.savedAt || 0);
    const age = Date.now() - savedAt;
    if (!savedAt || age < 0 || age > OVERVIEW_CACHE_STALE_MS) return null;
    if (!Array.isArray(parsed?.rows)) return null;
    return {
      rows: parsed.rows,
      savedAt,
      isFresh: age <= OVERVIEW_CACHE_TTL_MS,
    };
  } catch (_err) {
    return null;
  }
}

function writeOverviewCache(rows) {
  try {
    sessionStorage.setItem(OVERVIEW_CACHE_KEY, JSON.stringify({
      savedAt: Date.now(),
      rows: Array.isArray(rows) ? rows : [],
    }));
  } catch (_err) {
    // Ignore cache write failures (quota/private mode).
  }
}

function renderOverviewSkeleton() {
  if (!listEl) return;
  if (countLabelEl) countLabelEl.textContent = "불러오는 중";
  const card = `
    <article class="overview-skeleton-card" aria-hidden="true">
      <div class="overview-skeleton-line short"></div>
      <div class="overview-skeleton-line long"></div>
      <div class="overview-skeleton-line mid"></div>
    </article>`;
  listEl.innerHTML = card.repeat(4);
}

async function apiGet(url) {
  const resp = await fetch(url);
  const payload = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(payload.error || "요청 실패");
  return payload;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function normalizeCandidateId(value) {
  const text = String(value ?? "").trim();
  if (!text) return "";
  const lowered = text.toLowerCase();
  if (["undefined", "null", "none", "nan"].includes(lowered)) return "";
  return text;
}

function toDateLabel(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString("ko-KR");
}

function formatPresidentialElectionTitle(value) {
  const text = String(value ?? "").trim();
  if (!/^\d+$/.test(text)) return text || "선거 정보 없음";
  const round = Number(text);
  if (!Number.isFinite(round) || round < 1) return text || "선거 정보 없음";
  return `제${round}대 대통령 선거`;
}

function formatRate(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "미평가";
  return Number.isInteger(n) ? String(n) : n.toFixed(1).replace(/\.0$/, "");
}

function toPercent(rate) {
  const n = Number(rate);
  if (!Number.isFinite(n)) return 0;
  return Math.max(0, Math.min(100, (n / 5) * 100));
}

function hasEvaluation(row) {
  // avg_progress is null when nothing was evaluated, and Number(null)
  // is 0, so the average alone cannot tell "unevaluated" apart from a
  // genuine zero score. The evaluated item count can.
  const evaluatedCount = Number(row?.evaluated_count);
  if (!Number.isFinite(evaluatedCount) || evaluatedCount <= 0) return false;
  const avg = row?.avg_progress;
  return avg !== null && avg !== undefined && avg !== "" && Number.isFinite(Number(avg));
}

function progressCountText(row) {
  const target = Number(row?.target_count || 0);
  if (!Number.isFinite(target) || target <= 0) return "평가 대상 없음";
  const evaluated = Number(row?.evaluated_count || 0);
  return `평가 ${evaluated.toLocaleString("ko-KR")}/${target.toLocaleString("ko-KR")}`;
}

function renderElectionTypeOptions() {
  if (!electionTypeSelect) return;
  const current = electionTypeSelect.value;
  const typeSet = new Set();
  overviewRows.forEach((row) => {
    const electionType = String(row?.election_type || "").trim();
    if (electionType) typeSet.add(electionType);
  });
  const types = Array.from(typeSet).sort((a, b) => a.localeCompare(b, "ko"));
  const options = ['<option value="">전체</option>'];
  types.forEach((electionType) => {
    options.push(`<option value="${escapeHtml(electionType)}">${escapeHtml(electionType)}</option>`);
  });
  electionTypeSelect.innerHTML = options.join("");
  if (current && types.includes(current)) {
    electionTypeSelect.value = current;
  }
}

function renderList(filteredRows) {
  if (!listEl || !countLabelEl) return;
  countLabelEl.textContent = `${filteredRows.length}건`;

  if (!filteredRows.length) {
    listEl.innerHTML = '<article class="overview-item empty">조건에 맞는 결과가 없습니다.</article>';
    return;
  }

  listEl.innerHTML = filteredRows
    .map((row) => {
      const hasAvg = hasEvaluation(row);
      const avg = hasAvg ? Number(row?.avg_progress) : null;
      const percent = hasAvg ? toPercent(avg) : 0;
      const imageMarkup = row?.candidate_image
        ? `<img src="${escapeHtml(row.candidate_image)}" alt="${escapeHtml(row?.candidate_name || "정치인")}">`
        : '<div class="overview-avatar-empty">이미지</div>';
      const candidateId = normalizeCandidateId(row?.candidate_id);
      const detailHref = candidateId ? `/politicians/${encodeURIComponent(candidateId)}` : "#";
      const detailLabel = candidateId ? "상세 보기" : "상세 링크 없음";

      return `
        <article class="overview-item">
          ${imageMarkup}
          <div class="overview-main">
            <h4>${escapeHtml(row?.candidate_name || "이름 없음")}</h4>
            <p>${escapeHtml(row?.election_type || "기타")} · ${escapeHtml(formatPresidentialElectionTitle(row?.election_title))} · ${escapeHtml(toDateLabel(row?.election_date))}</p>
            <p>${escapeHtml(row?.party || "-")} · ${escapeHtml(row?.result || "-")} · ${escapeHtml(progressCountText(row))}</p>
          </div>
          <div class="overview-side">
            <div class="overview-bar" title="${hasAvg ? `평균 이행률 ${escapeHtml(formatRate(avg))}/5점` : "미평가"}">
              <span style="width:${percent}%;"></span>
            </div>
            <div class="score">${hasAvg ? `${escapeHtml(formatRate(avg))}/5점` : "미평가"}</div>
            <a class="overview-link" href="${detailHref}" ${candidateId ? "" : 'aria-disabled="true" tabindex="-1"'}>${detailLabel}</a>
          </div>
        </article>
      `;
    })
    .join("");
}

function applyFilters() {
  const electionType = String(electionTypeSelect?.value || "").trim();
  const keyword = String(keywordInput?.value || "").trim().toLowerCase();

  let filtered = overviewRows.slice();
  // Winners-first: default shows elected terms only; 전체 보기 reveals
  // losing/withdrawn candidacies too.
  const scope = String(scopeSelect?.value || "winners");
  if (scope !== "all") {
    filtered = filtered.filter((row) => String(row?.result || "").includes("당선"));
  }
  if (electionType) {
    filtered = filtered.filter((row) => String(row?.election_type || "") === electionType);
  }
  if (keyword) {
    filtered = filtered.filter((row) => {
      const haystack = [
        row?.candidate_name,
        row?.party,
        row?.election_type,
        formatPresidentialElectionTitle(row?.election_title),
        row?.result,
      ]
        .map((v) => String(v || ""))
        .join(" ")
        .toLowerCase();
      return haystack.includes(keyword);
    });
  }

  const sortMode = String(sortSelect?.value || "recent");
  if (sortMode === "evaluated") {
    filtered.sort((a, b) => (Number(b?.evaluated_count) || 0) - (Number(a?.evaluated_count) || 0));
  } else if (sortMode === "score") {
    filtered.sort((a, b) => {
      const aHas = hasEvaluation(a), bHas = hasEvaluation(b);
      if (!aHas && !bHas) return 0;
      if (!aHas) return 1;
      if (!bHas) return -1;
      return Number(b.avg_progress) - Number(a.avg_progress);
    });
  }

  if (summaryEl) {
    const evaluatedRows = filtered.filter((row) => hasEvaluation(row));
    const totalEvaluated = filtered.reduce((sum, row) => sum + (Number(row?.evaluated_count) || 0), 0);
    const totalTargets = filtered.reduce((sum, row) => sum + (Number(row?.target_count) || 0), 0);
    summaryEl.textContent = evaluatedRows.length
      ? `평가가 있는 정치인·선거 ${evaluatedRows.length}건 · 평가 항목 ${totalEvaluated.toLocaleString("ko-KR")}/${totalTargets.toLocaleString("ko-KR")}개`
      : "아직 평가가 등록된 정치인·선거가 없습니다.";
  }

  renderList(filtered);
}

function fetchOverview() {
  if (overviewFetchPromise) return overviewFetchPromise;
  overviewFetchPromise = (async () => {
    const payload = await apiGet(`/api/progress-overview?limit=${OVERVIEW_FETCH_LIMIT}&offset=0`);
    return payload;
  })().finally(() => {
    overviewFetchPromise = null;
  });
  return overviewFetchPromise;
}

async function loadOverview(forceNetwork = false) {
  // Stale-while-revalidate, same pattern as the politician list: paint the
  // session cache immediately, then replace it with the network result.
  // A fresh cache (e.g. just warmed by nav-intent prefetch) skips the
  // network entirely; manual refresh always bypasses the cache.
  const cached = forceNetwork ? null : readOverviewCache();
  if (cached) {
    overviewRows = cached.rows;
    renderElectionTypeOptions();
    applyFilters();
    if (cached.isFresh) {
      /* loaded banner removed (피클 P2) */
      return;
    }
    setMessage("저장된 이행현황을 표시 중입니다. 최신 정보를 확인하고 있습니다.", "info");
  } else if (!overviewRows.length) {
    renderOverviewSkeleton();
    setMessage("이행현황을 불러오는 중입니다...", "info");
  }

  try {
    const payload = await fetchOverview();
    if (payload.warning && cached) {
      // Partial data should not replace a usable cached list.
      setMessage("이행현황 일부를 불러오지 못해 저장된 목록을 표시 중입니다.", "info");
      return;
    }
    overviewRows = Array.isArray(payload.rows) ? payload.rows : [];
    if (!payload.warning) writeOverviewCache(overviewRows);
    renderElectionTypeOptions();
    applyFilters();
    if (payload.warning) {
      setMessage("이행현황 일부를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.", "error");
    } else {
      /* loaded banner removed (피클 P2) */
    }
  } catch (error) {
    if (cached || overviewRows.length) {
      // Keep the cached list on screen; a failed background refresh
      // should not blank a usable page.
      setMessage("저장된 이행현황을 표시 중입니다. 최신 정보를 불러오지 못했습니다.", "info");
    } else {
      if (listEl) {
        listEl.innerHTML = '<article class="overview-item empty">이행현황을 불러오지 못했습니다.</article>';
      }
      if (countLabelEl) countLabelEl.textContent = "0건";
      setMessage(error.message || "이행현황 조회 실패", "error");
    }
  }
}

function bindEvents() {
  electionTypeSelect?.addEventListener("change", applyFilters);
  keywordInput?.addEventListener("input", applyFilters);
  refreshBtn?.addEventListener("click", () => loadOverview(true));
  sortSelect?.addEventListener("change", applyFilters);
  scopeSelect?.addEventListener("change", applyFilters);
}

// This script is included at the end of the progress page body, so the
// elements above already exist. Start immediately instead of waiting for
// DOMContentLoaded: on a server cache miss the API can take 17-21s, and
// every head start counts.
if (window.location.pathname === "/progress") {
  bindEvents();
  loadOverview();
}
