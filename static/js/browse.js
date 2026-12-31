let cachedPoliticians = [];
let cachedPromiseCards = [];
let candidateMap = new Map();
const PROMISE_CACHE_KEY = "promise_cards_cache_v20261222";
const PROMISE_CACHE_TTL_MS = 90 * 1000;
const PROMISE_CACHE_STALE_MS = 10 * 60 * 1000;
const POLITICIAN_CACHE_KEY = "politician_list_cache_v20261222";
const POLITICIAN_CACHE_TTL_MS = 90 * 1000;
// A slightly stale list is still useful for first paint while the network
// refresh runs; older than this we fall back to the skeleton + network path.
const POLITICIAN_CACHE_STALE_MS = 10 * 60 * 1000;
let politicianFetchPromise = null;
// Candidate-election rows from /api/progress-overview. Winner status
// now comes from /api/politicians ever_elected; these rows are only
// what lets an election selection show every candidate who ran in
// that election (not only those whose most recent election it was).
// Shared cache key with the progress/home pages.
const OVERVIEW_CACHE_KEY = "progress_overview_cache_v20261221";
const OVERVIEW_CACHE_TTL_MS = 90 * 1000;
const OVERVIEW_CACHE_STALE_MS = 10 * 60 * 1000;
let cachedOverviewRows = [];
let overviewFetchPromise = null;

// Winners first: the default exposure is people who were elected and
// whose pledges can actually be tracked for fulfillment. Losing
// candidates stay reachable through an election selection or the
// explicit 전체 보기 scope, never fully hidden. The same rule is
// office-agnostic (대통령/국회의원 alike) because it keys off the
// election result, not the office.
function isWinnerResultValue(value) {
  if (value === true) return true;
  const normalized = String(value ?? "").trim().toLowerCase();
  if (["1", "true", "t", "yes", "y", "win", "winner", "elected"].includes(normalized)) return true;
  return normalized.includes("당선");
}

function politicianIsWinner(row) {
  // ever_elected is the authoritative "won at least once" signal from
  // /api/politicians. result alone is only the most recent election,
  // which would hide past winners who lost their latest race.
  if (typeof row?.ever_elected === "boolean") return row.ever_elected;
  if (row?.ever_elected !== undefined && row?.ever_elected !== null) {
    return isWinnerResultValue(row.ever_elected);
  }
  // Older cached payloads without the field: office/term fallback.
  return Boolean(String(row?.position || "").trim() || row?.term_start);
}

function promiseIsEvaluated(row) {
  const count = Number(row?.evaluated_count);
  return Number.isFinite(count) && count > 0;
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
    return { rows: parsed.rows, isFresh: age <= OVERVIEW_CACHE_TTL_MS };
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

async function fetchOverviewRows() {
  if (overviewFetchPromise) return overviewFetchPromise;
  overviewFetchPromise = (async () => {
    const payload = await apiGet("/api/progress-overview?limit=200&offset=0");
    cachedOverviewRows = Array.isArray(payload?.rows) ? payload.rows : [];
    writeOverviewCache(cachedOverviewRows);
    return cachedOverviewRows;
  })();
  try {
    return await overviewFetchPromise;
  } finally {
    overviewFetchPromise = null;
  }
}
const PROMISE_LIST_STATE_KEY = "promise_list_state_v1";
const PROMISE_PAGE_SIZE = 10;
let promiseVisibleCount = PROMISE_PAGE_SIZE;

// Topic groups are a UI mapping over the existing (overlapping) field
// categories; taxonomy consolidation is a data-side task. Keep in sync
// with TOPIC_GROUPS in home.js: the home topic count and this list
// filter must use the exact same category-keyword predicate so the
// number on the home matches the filtered result count here.
const PROMISE_TOPIC_GROUPS = [
  { label: "경제 · 재정", keywords: ["재정", "경제"] },
  { label: "복지 · 보건", keywords: ["복지", "보건"] },
  { label: "교육", keywords: ["교육"] },
  { label: "국방 · 외교 · 통일", keywords: ["국방", "통일", "외교"] },
  { label: "정치 · 행정 · 사법", keywords: ["정치", "행정", "사법"] },
  { label: "산업 · 과학기술", keywords: ["산업", "과학", "정보통신"] },
  { label: "노동", keywords: ["노동"] },
  { label: "건설 · 교통 · 주거", keywords: ["건설", "교통", "주거"] },
  { label: "환경 · 기후", keywords: ["환경", "기후"] },
  { label: "농림 · 수산", keywords: ["농림", "수산", "농민"] },
];

function promiseTopicGroup(label) {
  return PROMISE_TOPIC_GROUPS.find((group) => group.label === label) || null;
}

function promiseMatchesTopic(row, label) {
  const group = promiseTopicGroup(label);
  if (!group) return true;
  const category = String(row?.category || "");
  return group.keywords.some((keyword) => category.includes(keyword));
}

// Office axis for the filter hierarchy (직책 → 선거 → 지역구 → 정당 →
// 주제 → 상태). Derived from election_type so 국회의원 data slots in
// without a structure change once it arrives.
function promiseOfficeLabel(row) {
  const type = String(row?.election_type || "").trim();
  if (type.includes("국회") || type.includes("총선")) return "국회의원";
  if (type.includes("대통령")) return "대통령";
  return type;
}

// Score bands for the status filter. evaluated_count separates a
// genuinely evaluated 0 from an unevaluated pledge: unevaluated rows
// match only the 미평가 band, never a numeric band.
function promiseMatchesStatus(row, status) {
  if (!status) return true;
  if (status === "unevaluated") return !promiseIsEvaluated(row);
  if (!promiseIsEvaluated(row)) return false;
  const score = Number(row?.progress_rate);
  if (!Number.isFinite(score)) return false;
  if (status === "high") return score >= 4;
  if (status === "mid-high") return score >= 3 && score < 4;
  if (status === "mid-low") return score >= 2 && score < 3;
  if (status === "low") return score < 2;
  return true;
}

function debounce(fn, wait = 120) {
  let timer = null;
  return (...args) => {
    if (timer) window.clearTimeout(timer);
    timer = window.setTimeout(() => fn(...args), wait);
  };
}

function readPromiseCardsCache() {
  try {
    const raw = sessionStorage.getItem(PROMISE_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const savedAt = Number(parsed?.savedAt || 0);
    const age = Date.now() - savedAt;
    if (!savedAt || age < 0 || age > PROMISE_CACHE_STALE_MS) return null;
    const candidates = Array.isArray(parsed?.candidates) ? parsed.candidates : [];
    const promises = Array.isArray(parsed?.promises) ? parsed.promises : [];
    if (!promises.length) return null;
    return { candidates, promises, isFresh: age <= PROMISE_CACHE_TTL_MS };
  } catch (_err) {
    return null;
  }
}

function writePromiseCardsCache(payload) {
  try {
    const candidates = Array.isArray(payload?.candidates) ? payload.candidates : [];
    const promises = Array.isArray(payload?.promises) ? payload.promises : [];
    const row = JSON.stringify({
      savedAt: Date.now(),
      candidates,
      promises,
    });
    sessionStorage.setItem(PROMISE_CACHE_KEY, row);
  } catch (_err) {
    // Ignore cache write failures (quota/private mode).
  }
}

function readPoliticiansCache() {
  try {
    const raw = sessionStorage.getItem(POLITICIAN_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const savedAt = Number(parsed?.savedAt || 0);
    const age = Date.now() - savedAt;
    if (!savedAt || age < 0 || age > POLITICIAN_CACHE_STALE_MS) return null;
    if (!Array.isArray(parsed?.politicians)) return null;
    if (parsed.politicians.some((row) => !Object.hasOwn(row, "representative_election"))) return null;
    return {
      politicians: parsed.politicians,
      savedAt,
      isFresh: age <= POLITICIAN_CACHE_TTL_MS,
    };
  } catch (_err) {
    return null;
  }
}

function writePoliticiansCache(politicians) {
  try {
    sessionStorage.setItem(POLITICIAN_CACHE_KEY, JSON.stringify({
      savedAt: Date.now(),
      politicians: Array.isArray(politicians) ? politicians : [],
    }));
  } catch (_err) {
    // Ignore cache write failures (quota/private mode).
  }
}

function applyPoliticians(rows) {
  cachedPoliticians = Array.isArray(rows) ? rows : [];
  candidateMap = new Map(cachedPoliticians.map((row) => [String(row.id), row]));
}

// 뒤로 가기로 목록에 돌아왔을 때 검색·필터·정렬·스크롤을 복원하기 위한 상태 저장.
// 브라우저가 입력값을 복원해도 select 옵션은 데이터 로딩 후에야 채워져 값이 유실될 수 있다.
function savePromiseListState() {
  try {
    const state = {
      keyword: document.getElementById("promiseSearchInput")?.value || "",
      candidateId: document.getElementById("promiseCandidateFilter")?.value || "",
      office: document.getElementById("promiseOfficeFilter")?.value || "",
      electionId: document.getElementById("promiseElectionFilter")?.value || "",
      party: document.getElementById("promisePartyFilter")?.value || "",
      category: document.getElementById("promiseCategoryFilter")?.value || "",
      status: document.getElementById("promiseStatusFilter")?.value || "",
      sort: document.getElementById("promiseSortSelect")?.value || "recent",
      scope: document.getElementById("promiseScopeFilter")?.value || "winners",
      visibleCount: promiseVisibleCount,
      scrollY: window.scrollY || 0,
      savedAt: Date.now(),
    };
    sessionStorage.setItem(PROMISE_LIST_STATE_KEY, JSON.stringify(state));
  } catch (_err) {
    // Ignore storage failures (private mode).
  }
}

function restorePromiseListState() {
  try {
    const raw = sessionStorage.getItem(PROMISE_LIST_STATE_KEY);
    if (!raw) return null;
    const state = JSON.parse(raw);
    if (!state || typeof state !== "object") return null;
    const setValue = (id, value) => {
      const el = document.getElementById(id);
      if (!el || value == null) return;
      const text = String(value);
      if (el.tagName === "SELECT" && text && !Array.from(el.options).some((opt) => opt.value === text)) return;
      el.value = text;
    };
    setValue("promiseSearchInput", state.keyword || "");
    setValue("promiseCandidateFilter", state.candidateId || "");
    setValue("promiseOfficeFilter", state.office || "");
    setValue("promiseElectionFilter", state.electionId || "");
    setValue("promisePartyFilter", state.party || "");
    // Older saved states hold a raw category instead of a topic group;
    // map it to the group that contains it so back-navigation still
    // restores a comparable filter.
    const savedTopic = promiseTopicGroup(state.category)
      ? state.category
      : (PROMISE_TOPIC_GROUPS.find((group) =>
          group.keywords.some((keyword) => String(state.category || "").includes(keyword)))?.label || "");
    setValue("promiseCategoryFilter", savedTopic);
    setValue("promiseStatusFilter", state.status || "");
    setValue("promiseSortSelect", state.sort || "recent");
    setValue("promiseScopeFilter", state.scope || "winners");
    const savedVisible = Number(state.visibleCount);
    promiseVisibleCount = Number.isFinite(savedVisible) && savedVisible > PROMISE_PAGE_SIZE
      ? Math.ceil(savedVisible / PROMISE_PAGE_SIZE) * PROMISE_PAGE_SIZE
      : PROMISE_PAGE_SIZE;
    return state;
  } catch (_err) {
    return null;
  }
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

function toDateKey(value) {
  const text = String(value || "").trim();
  const plain = text.match(/^(\d{4}-\d{2}-\d{2})/);
  if (plain) return plain[1];
  if (!text) return "";
  const parsed = new Date(text);
  if (Number.isNaN(parsed.getTime())) return "";
  const year = parsed.getFullYear();
  const month = String(parsed.getMonth() + 1).padStart(2, "0");
  const day = String(parsed.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function todayDateKey() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function getPublicPositionLabel(row) {
  const rawPosition = String(row?.position || "").trim();
  if (!rawPosition.includes("대통령")) return "";

  const today = todayDateKey();
  const termStart = toDateKey(row?.term_start);
  const termEnd = toDateKey(row?.term_end);

  if (termEnd && today > termEnd) return "전 대통령";
  if (termStart && today < termStart) return "대통령";
  return "대통령";
}

function splitCategory(category) {
  const parts = String(category || "")
    .split(/[>,/|]/g)
    .map((v) => v.trim())
    .filter(Boolean);
  return {
    primary: parts[0] || "미분류",
    secondary: parts[1] || "",
  };
}

function promiseSummaryText(row) {
  const content = String(row?.content || "").trim();
  if (!content) return "";
  // The list API currently fills content with a repeated template sentence
  // rather than a real summary. Hide that boilerplate; show real summaries
  // unchanged if the API starts providing them.
  if (/분야 공약입니다\. 상세 내용은 후보 상세 페이지에서 확인할 수 있습니다\.$/.test(content)) return "";
  return content;
}

function toProgressValue(value) {
  // Number(null) and Number("") are 0, which would label unevaluated
  // pledges as a real 0-point score. Treat missing values as unevaluated.
  if (value === null || value === undefined || String(value).trim() === "") return null;
  const n = Number(value);
  if (!Number.isFinite(n) || n < 0 || n > 5) return null;
  return Math.round(n * 100) / 100;
}

function progressText(value) {
  const n = toProgressValue(value);
  if (n === null) return "미평가";
  // Show up to two decimals so the displayed score never contradicts
  // the status band it was filtered into (2.96 must not read as 3/5점
  // inside the "2점 이상 3점 미만" band).
  const text = n.toFixed(2).replace(/\.?0+$/, "");
  return `${text}/5점`;
}

function progressPercent(value) {
  const n = toProgressValue(value);
  if (n === null) return 0;
  return Math.max(0, Math.min(100, (n / 5) * 100));
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sanitizeUrl(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  try {
    const parsed = new URL(raw, window.location.origin);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.href;
  } catch (_err) {
    return "";
  }
  return "";
}

function normalizeCandidateId(value) {
  const text = String(value ?? "").trim();
  if (!text) return "";
  const lowered = text.toLowerCase();
  if (["undefined", "null", "none", "nan"].includes(lowered)) return "";
  return text;
}

let browseMessageTimer = null;

function setBrowseMessage(text, type = "info") {
  const el = document.getElementById("browseMessage");
  if (!el) return;
  if (browseMessageTimer) {
    clearTimeout(browseMessageTimer);
    browseMessageTimer = null;
  }
  el.className = `browse-message ${type}`;
  el.textContent = text;
  // 성공 배너는 잠시 뒤 자동으로 사라져 화면을 계속 차지하지 않게 한다.
  if (type === "success") {
    browseMessageTimer = setTimeout(() => {
      el.className = "browse-message";
      el.textContent = "";
      browseMessageTimer = null;
    }, 3500);
  }
}

function clearBrowseMessage() {
  const el = document.getElementById("browseMessage");
  if (!el) return;
  if (browseMessageTimer) {
    clearTimeout(browseMessageTimer);
    browseMessageTimer = null;
  }
  el.className = "browse-message";
  el.textContent = "";
}

function renderBrowseSkeleton(listId, label, count = 4) {
  const listEl = document.getElementById(listId);
  if (!listEl) return;
  const cards = Array.from({ length: count }, () => `
      <article class="browse-skeleton-card" aria-hidden="true">
        <div class="browse-skeleton-line short"></div>
        <div class="browse-skeleton-line long"></div>
        <div class="browse-skeleton-line mid"></div>
      </article>`).join("");
  listEl.innerHTML = `<p class="browse-loading-label" role="status">${escapeHtml(label)}</p>${cards}`;
}

async function apiPost(url, body) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const payload = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(payload.error || "요청에 실패했습니다.");
  return payload;
}

async function apiGet(url) {
  const resp = await fetch(url);
  const payload = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(payload.error || "요청에 실패했습니다.");
  return payload;
}

const reportsInFlight = new Set();

async function reportTarget({ candidateId = null, pledgeId = null }, button) {
  const key = candidateId ? `candidate:${candidateId}` : `pledge:${pledgeId}`;
  if (reportsInFlight.has(key)) return false;
  reportsInFlight.add(key);
  if (button) {
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
  }
  clearBrowseMessage();
  try {
    return await submitReportTarget({ candidateId, pledgeId });
  } finally {
    reportsInFlight.delete(key);
    if (button) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }
}

async function submitReportTarget({ candidateId = null, pledgeId = null }) {
  if (!String(window.APP_CONTEXT?.userId || "").trim()) {
    throw new Error("로그인 후 신고할 수 있습니다.");
  }
  const reason = prompt("신고 사유를 입력해 주세요.", "부적합한 내용");
  if (reason === null) return false;
  if (!reason.trim()) throw new Error("신고 사유를 입력해 주세요.");
  const result = await apiPost("/api/report", {
    candidate_id: candidateId,
    pledge_id: pledgeId,
    reason: reason.trim(),
    report_type: "신고",
    reason_category: "콘텐츠 신고",
    target_url: window.location.href,
  });
  if (result?.ok !== true) throw new Error("신고 접수 여부를 확인하지 못했습니다.");
  return true;
}

function renderPoliticians(items) {
  const listEl = document.getElementById("politicianList");
  if (!listEl) return;
  if (!items.length) {
    listEl.innerHTML = '<p class="empty">조건에 맞는 정치인이 없습니다.</p>';
    return;
  }

  listEl.innerHTML = items
    .map(
      (c) => {
        const rawCandidateId = normalizeCandidateId(c.id);
        const candidateId = escapeHtml(rawCandidateId);
        const candidateName = escapeHtml(c.name || "-");
        const publicPosition = getPublicPositionLabel(c);
        const position = escapeHtml(publicPosition || "-");
        const selectedElection = getPoliticianFilterValues().election;
        const filteredElection = selectedElection && cachedOverviewRows.find((row) =>
          String(row.candidate_id) === String(c.id) &&
          formatPresidentialElectionTitle(row.election_title) === selectedElection);
        const rep = filteredElection || c.representative_election || c;
        const party = escapeHtml(rep.party || "-");
        const bioLine = [publicPosition, rep.party].map((v) => String(v || "").trim()).filter(Boolean).join(" · ") || "-";
        const electionTitle = escapeHtml(formatPresidentialElectionTitle(rep.election_title));
        const result = escapeHtml(rep.result || "");
        const indirect = String(rep.election_date || "").slice(0, 10) === "1960-08-12" &&
          formatPresidentialElectionTitle(rep.election_title) === "제4대 대통령 선거";
        const imageUrl = sanitizeUrl(c.image);
        return `
    <article class="politician-card" data-candidate-id="${candidateId}">
      <div class="politician-card-head ${imageUrl ? "" : "no-photo"}">
        ${imageUrl ? `<img src="${imageUrl}" alt="${candidateName || "정치인"}" width="82" height="82" loading="lazy" decoding="async">` : ""}
        <div class="politician-actions" aria-hidden="true">
          <span class="action-chip">상세</span>
          <span class="action-chip action-primary">공약</span>
        </div>
      </div>
      <div class="meta">
        <h3><a class="politician-card-link" href="/politicians/${encodeURIComponent(rawCandidateId)}">${candidateName}</a></h3>
        <p class="bio">${escapeHtml(bioLine)}</p>
        <div class="politician-stats">
          <span><strong>${electionTitle}</strong> ${result || "선거 이력"}</span>
          <span><strong>${party}</strong> 정당 (표시 선거)</span>
          ${indirect ? '<span>국회 간선</span>' : ''}
          ${publicPosition ? `<span><strong>${position}</strong> 직책</span>` : ""}
        </div>
        <div class="card-actions-row">
          <button type="button" class="report-btn report-btn-quiet" data-action="report-candidate" data-id="${candidateId}" aria-label="${candidateName} 정보 신고">정보 신고</button>
        </div>
      </div>
    </article>
  `;
      }
    )
    .join("");
}

function renderPromises(items) {
  const listEl = document.getElementById("promiseList");
  if (!listEl) return;

  if (!items.length) {
    listEl.innerHTML = '<p class="empty">조건에 맞는 공약이 없습니다. 필터를 초기화하거나 조건을 넓혀 보세요.</p>';
    return;
  }

  listEl.innerHTML = items
    .map((row) => {
      const candidateName = candidateMap.get(String(row.candidate_id))?.name || "정치인 정보 없음";
      const office = promiseOfficeLabel(row);
      const electionLine = `${formatPresidentialElectionTitle(row.election_title)} · ${toDateLabel(row.election_date)}`;
      const partyLine = [office, row.party, row.result].map((v) => String(v || "").trim()).filter(Boolean).join(" · ");
      const categoryInfo = splitCategory(row.category);
      const evaluated = promiseIsEvaluated(row);
      const progressValue = evaluated ? progressText(row.progress_rate) : "미평가";
      const progressTitle = evaluated
        ? `이행 점수 ${progressValue} (세부 이행항목별 점수의 평균, 평가 ${Number(row.evaluated_count) || 0}/${Number(row.target_count) || 0}개 항목)`
        : "아직 평가되지 않은 공약입니다. 0점과 다릅니다.";
      const progressWidth = evaluated ? progressPercent(row.progress_rate) : 0;
      const content = promiseSummaryText(row);
      const candidateId = escapeHtml(normalizeCandidateId(row.candidate_id));
      const candidateElectionId = escapeHtml(row.candidate_election_id || "");
      const pledgeId = escapeHtml(row.pledge_id || "");
      const ariaName = escapeHtml(`${candidateName} ${row.promise_title || "공약"} 상세 보기`);

      return `
      <article
        class="promise-card promise-row clickable no-avatar"
        data-candidate-id="${candidateId}"
        data-candidate-election-id="${candidateElectionId}"
        data-pledge-id="${pledgeId}"
      >
        <div class="promise-row-main">
          <h3 class="promise-name">${escapeHtml(row.promise_title || "제목 없음")}</h3>
          ${content ? `<p class="promise-summary">${escapeHtml(content)}</p>` : ""}
          <div class="card-actions-row">
            <a class="report-btn report-btn-quiet" href="/promises/${encodeURIComponent(row.pledge_id || "")}" aria-label="${ariaName}">공약 상세</a>
            <button type="button" class="report-btn report-btn-quiet" data-action="report-pledge" data-id="${pledgeId}">정보 신고</button>
          </div>
        </div>
        <div class="promise-row-who">
          <p class="promise-row-candidate">${escapeHtml(candidateName)}</p>
          <p class="bio">${escapeHtml(electionLine)}</p>
          <p class="bio">${escapeHtml(partyLine || "-")}</p>
        </div>
        <div class="promise-meta">
          <span class="category">${escapeHtml(categoryInfo.primary)}</span>
          ${categoryInfo.secondary ? `<span class="category-sub">${escapeHtml(categoryInfo.secondary)}</span>` : ""}
        </div>
        <div class="promise-progress-row" title="${escapeHtml(progressTitle)}">
          <span class="promise-progress-value">${escapeHtml(progressValue)}</span>
          <div class="promise-progress-track"><span style="width:${progressWidth}%;"></span></div>
        </div>
      </article>
    `;
    })
    .join("");
}

function politicianElectionLabel(row) {
  return formatPresidentialElectionTitle(row?.election_title);
}

function politicianElectionYear(row) {
  const year = Number(row?.election_year);
  return Number.isFinite(year) && year > 0 ? year : 0;
}

function getPoliticianFilterValues() {
  return {
    keyword: document.getElementById("politicianSearchInput")?.value.trim().toLowerCase() || "",
    election: document.getElementById("politicianElectionFilter")?.value || "",
    party: document.getElementById("politicianPartyFilter")?.value || "",
    sort: document.getElementById("politicianSortSelect")?.value || "name",
    scope: document.getElementById("politicianScopeFilter")?.value || "winners",
  };
}

function sortPoliticians(rows, sortMode = "name") {
  return rows.slice().sort((a, b) => {
    const byName = String(a.name || "").localeCompare(String(b.name || ""), "ko");
    if (sortMode === "recent" || sortMode === "oldest") {
      const byYear = sortMode === "recent"
        ? politicianElectionYear(b) - politicianElectionYear(a)
        : politicianElectionYear(a) - politicianElectionYear(b);
      if (byYear !== 0) return byYear;
    } else if (sortMode === "party") {
      const byParty = String(a.party || "").localeCompare(String(b.party || ""), "ko");
      if (byParty !== 0) return byParty;
    }
    return byName;
  });
}

function filterPoliticians() {
  const { keyword, election, party, sort, scope } = getPoliticianFilterValues();
  // Selecting an election shows everyone who ran in it, winners and
  // losers alike. The overview rows carry every candidate-election
  // link; until they load, fall back to the latest-election label.
  const electionCandidateIds = election && cachedOverviewRows.length
    ? new Set(
        cachedOverviewRows
          .filter((row) => String(row?.election_title || "").trim() === election)
          .map((row) => String(row?.candidate_id || ""))
      )
    : null;
  const filtered = cachedPoliticians.filter((c) => {
    const keywordMatched = !keyword || [c.name, c.party, getPublicPositionLabel(c)]
      .some((v) => String(v || "").toLowerCase().includes(keyword));
    // party comes from each politician's most recent election link
    // (see apply_candidate_latest_fields), so it is a "latest
    // election" filter, not a current-party filter.
    const electionMatched = !election
      || (electionCandidateIds ? electionCandidateIds.has(String(c.id || "")) : politicianElectionLabel(c) === election);
    const partyMatched = !party || String(c.party || "").trim() === party;
    // Default scope is winners only; an election selection or the
    // 전체 보기 scope lifts that restriction.
    const scopeMatched = Boolean(election) || scope === "all" || politicianIsWinner(c);
    return keywordMatched && electionMatched && partyMatched && scopeMatched;
  });
  return sortPoliticians(filtered, sort);
}

function updatePoliticianResultCount(matchedCount) {
  const el = document.getElementById("politicianResultCount");
  if (!el) return;
  el.textContent = `전체 ${cachedPoliticians.length}명 중 ${matchedCount}명 표시`;
}

function updatePoliticianScopeNote() {
  const el = document.getElementById("politicianScopeNote");
  if (!el) return;
  const { election, scope } = getPoliticianFilterValues();
  // An election selection overrides the scope dropdown: everyone who
  // ran is shown even while the dropdown still reads 당선자만. Say so
  // explicitly so the label never contradicts the list.
  el.textContent = election
    ? "현재 표시 범위: 선택한 선거 후보 전체 (낙선·사퇴 포함)"
    : scope === "all"
      ? "현재 표시 범위: 전체 보기"
      : "현재 표시 범위: 당선자만";
}

function populatePoliticianElectionFilter() {
  const select = document.getElementById("politicianElectionFilter");
  if (!select) return;
  const current = select.value;
  const byLabel = new Map();
  cachedPoliticians.forEach((row) => {
    const label = politicianElectionLabel(row);
    if (!label || label === "선거 정보 없음") return;
    byLabel.set(label, { label, year: politicianElectionYear(row) });
  });
  // Elections whose candidates all ran again later would be missing
  // from the latest-election labels; the overview rows list them all.
  cachedOverviewRows.forEach((row) => {
    const label = String(row?.election_title || "").trim();
    if (!label || byLabel.has(label)) return;
    const year = Number(String(row?.election_date || "").slice(0, 4));
    byLabel.set(label, { label, year: Number.isFinite(year) ? year : 0 });
  });
  const rows = Array.from(byLabel.values())
    .sort((a, b) => b.year - a.year || a.label.localeCompare(b.label, "ko"));
  select.innerHTML = '<option value="">전체 선거</option>' + rows.map((row) => `<option value="${escapeHtml(row.label)}">${escapeHtml(row.label)}</option>`).join("");
  if (current && rows.some((row) => row.label === current)) select.value = current;
}

function populatePoliticianPartyFilter() {
  const select = document.getElementById("politicianPartyFilter");
  if (!select) return;
  const current = select.value;
  const parties = Array.from(
    new Set(cachedPoliticians.map((row) => String(row.party || "").trim()).filter(Boolean))
  ).sort((a, b) => a.localeCompare(b, "ko"));
  select.innerHTML = '<option value="">전체 정당</option>' + parties.map((party) => `<option value="${escapeHtml(party)}">${escapeHtml(party)}</option>`).join("");
  if (current && parties.includes(current)) select.value = current;
}

function getPromiseFilterValues() {
  return {
    keyword: document.getElementById("promiseSearchInput")?.value.trim().toLowerCase() || "",
    candidateId: document.getElementById("promiseCandidateFilter")?.value || "",
    office: document.getElementById("promiseOfficeFilter")?.value || "",
    electionId: document.getElementById("promiseElectionFilter")?.value || "",
    party: document.getElementById("promisePartyFilter")?.value || "",
    category: document.getElementById("promiseCategoryFilter")?.value || "",
    status: document.getElementById("promiseStatusFilter")?.value || "",
    sort: document.getElementById("promiseSortSelect")?.value || "recent",
    scope: document.getElementById("promiseScopeFilter")?.value || "winners",
  };
}

function hasActivePromiseFilters() {
  const v = getPromiseFilterValues();
  return Boolean(v.keyword || v.candidateId || v.office || v.electionId || v.party || v.category || v.status);
}

function promiseCandidateName(row) {
  return String(candidateMap.get(String(row.candidate_id))?.name || "");
}

function comparePromiseOrder(a, b) {
  const byPledge = Number(a.pledge_sort_order || 999999) - Number(b.pledge_sort_order || 999999);
  if (!Number.isNaN(byPledge) && byPledge !== 0) return byPledge;
  const byPromise = Number(a.promise_sort_order || 999999) - Number(b.promise_sort_order || 999999);
  if (!Number.isNaN(byPromise) && byPromise !== 0) return byPromise;
  return String(a.promise_title || "").localeCompare(String(b.promise_title || ""), "ko");
}

function sortPromiseCards(rows, sortMode = "recent") {
  return rows.slice().sort((a, b) => {
    const dateA = String(a.election_date || "");
    const dateB = String(b.election_date || "");
    if (sortMode === "oldest") {
      const byDate = dateA.localeCompare(dateB);
      if (byDate !== 0) return byDate;
    } else if (sortMode === "score-desc" || sortMode === "score-asc") {
      const evalA = promiseIsEvaluated(a);
      const evalB = promiseIsEvaluated(b);
      if (evalA !== evalB) return evalA ? -1 : 1;
      const scoreA = Number(a.progress_rate);
      const scoreB = Number(b.progress_rate);
      const byScore = sortMode === "score-desc" ? scoreB - scoreA : scoreA - scoreB;
      if (Number.isFinite(byScore) && byScore !== 0) return byScore;
      const byDate = dateB.localeCompare(dateA);
      if (byDate !== 0) return byDate;
    } else if (sortMode === "candidate") {
      const byCandidate = promiseCandidateName(a).localeCompare(promiseCandidateName(b), "ko");
      if (byCandidate !== 0) return byCandidate;
      const byDate = dateB.localeCompare(dateA);
      if (byDate !== 0) return byDate;
    } else if (sortMode === "title") {
      const byTitle = String(a.promise_title || "").localeCompare(String(b.promise_title || ""), "ko");
      if (byTitle !== 0) return byTitle;
      const byDate = dateB.localeCompare(dateA);
      if (byDate !== 0) return byDate;
    } else {
      // Default: most recent election first.
      const byDate = dateB.localeCompare(dateA);
      if (byDate !== 0) return byDate;
      const byCandidate = promiseCandidateName(a).localeCompare(promiseCandidateName(b), "ko");
      if (byCandidate !== 0) return byCandidate;
    }
    return comparePromiseOrder(a, b);
  });
}

function filterPromiseCards() {
  const { keyword, candidateId, office, electionId, party, category, status, sort, scope } = getPromiseFilterValues();
  const filtered = cachedPromiseCards.filter((row) => {
    const candidateName = candidateMap.get(String(row.candidate_id))?.name || "";
    const keywordMatched = !keyword || [row.promise_title, candidateName].some((v) => String(v || "").toLowerCase().includes(keyword));
    const candidateMatched = !candidateId || String(row.candidate_id || "") === String(candidateId);
    const officeMatched = !office || promiseOfficeLabel(row) === office;
    const electionMatched = !electionId || String(row.election_id || "") === String(electionId);
    const partyMatched = !party || String(row.party || "").trim() === party;
    const categoryMatched = !category || promiseMatchesTopic(row, category);
    const statusMatched = promiseMatchesStatus(row, status);
    // Default scope is winners' pledges only. Selecting an election
    // (everyone who ran in it) or a specific politician, or choosing
    // 전체 보기, lifts that restriction.
    const scopeMatched = scope === "all" || Boolean(electionId) || Boolean(candidateId)
      || isWinnerResultValue(row.result);
    return keywordMatched && candidateMatched && officeMatched && electionMatched && partyMatched && categoryMatched && statusMatched && scopeMatched;
  });

  return sortPromiseCards(filtered, sort);
}

function updatePromiseResultCount(matchedCount, shownCount) {
  const el = document.getElementById("promiseResultCount");
  if (!el) return;
  el.textContent = `전체 ${cachedPromiseCards.length}개 · 조건에 맞는 공약 ${matchedCount}개 중 ${shownCount}개 표시`;
}

function updatePromiseScopeNote() {
  const el = document.getElementById("promiseScopeNote");
  if (!el) return;
  const { candidateId, electionId, scope } = getPromiseFilterValues();
  el.textContent = electionId
    ? "현재 표시 범위: 선택한 선거 후보 전체의 공약 (낙선·사퇴 포함)"
    : candidateId
      ? "현재 표시 범위: 선택한 정치인의 공약 전체"
      : scope === "all"
        ? "현재 표시 범위: 전체 보기"
        : "현재 표시 범위: 당선자 공약만";
}

function populateCandidateFilter() {
  const select = document.getElementById("promiseCandidateFilter");
  if (!select) return;
  const current = select.value;

  const rows = Array.from(
    new Map(
      cachedPromiseCards
        .map((row) => {
          const id = String(row.candidate_id || "");
          const name = candidateMap.get(id)?.name;
          if (!id || !name) return null;
          return [id, { id, name }];
        })
        .filter(Boolean)
    ).values()
  ).sort((a, b) => String(a.name).localeCompare(String(b.name), "ko"));

  select.innerHTML = '<option value="">전체 정치인</option>' + rows.map((row) => `<option value="${escapeHtml(row.id)}">${escapeHtml(row.name)}</option>`).join("");
  if (current && rows.some((row) => String(row.id) === String(current))) select.value = current;
}

function populateElectionFilter() {
  const select = document.getElementById("promiseElectionFilter");
  if (!select) return;
  const current = select.value;

  const rows = Array.from(
    new Map(
      cachedPromiseCards
        .map((row) => {
          const id = String(row.election_id || "");
          if (!id) return null;
          const label = `${row.election_type || "선거"} · ${formatPresidentialElectionTitle(row.election_title)} · ${toDateLabel(row.election_date)}`;
          return [id, { id, label, date: row.election_date || "" }];
        })
        .filter(Boolean)
    ).values()
  ).sort((a, b) => String(b.date).localeCompare(String(a.date)));

  select.innerHTML = '<option value="">전체 선거</option>' + rows.map((row) => `<option value="${escapeHtml(row.id)}">${escapeHtml(row.label)}</option>`).join("");
  if (current && rows.some((row) => String(row.id) === String(current))) select.value = current;
}

function populateOfficeFilter() {
  const select = document.getElementById("promiseOfficeFilter");
  const field = document.getElementById("promiseOfficeField");
  if (!select) return;
  const current = select.value;
  const offices = Array.from(
    new Set(cachedPromiseCards.map((row) => promiseOfficeLabel(row)).filter(Boolean))
  ).sort((a, b) => a.localeCompare(b, "ko"));
  select.innerHTML = '<option value="">전체 직책</option>' + offices.map((office) => `<option value="${escapeHtml(office)}">${escapeHtml(office)}</option>`).join("");
  if (current && offices.includes(current)) select.value = current;
  // The axis is in place for 국회의원 expansion; show it once the data
  // actually carries an office value.
  if (field) field.hidden = offices.length === 0;
}

function populatePartyFilter() {
  const select = document.getElementById("promisePartyFilter");
  if (!select) return;
  const current = select.value;
  const parties = Array.from(
    new Set(cachedPromiseCards.map((row) => String(row.party || "").trim()).filter(Boolean))
  ).sort((a, b) => a.localeCompare(b, "ko"));
  select.innerHTML = '<option value="">전체 정당</option>' + parties.map((party) => `<option value="${escapeHtml(party)}">${escapeHtml(party)}</option>`).join("");
  if (current && parties.includes(current)) select.value = current;
}

function populateCategoryFilter() {
  const select = document.getElementById("promiseCategoryFilter");
  if (!select) return;
  const current = select.value;

  // Only topic groups that actually match pledges are offered, with the
  // same counts the home topic entry shows. Counts follow the current
  // scope (winners by default, everyone once an election/politician is
  // picked or 전체 보기 is chosen) so the dropdown never disagrees
  // with the filtered result.
  const { candidateId, electionId, scope } = getPromiseFilterValues();
  const inScope = (row) => scope === "all" || Boolean(electionId) || Boolean(candidateId)
    || isWinnerResultValue(row.result);
  const groups = PROMISE_TOPIC_GROUPS
    .map((group) => ({
      label: group.label,
      count: cachedPromiseCards.filter((row) => inScope(row) && promiseMatchesTopic(row, group.label)).length,
    }))
    .filter((group) => group.count > 0);

  select.innerHTML = '<option value="">전체 주제</option>' + groups.map((group) => `<option value="${escapeHtml(group.label)}">${escapeHtml(group.label)} (${group.count}건)</option>`).join("");
  if (current && groups.some((group) => group.label === current)) select.value = current;
}

async function fetchPoliticians() {
  if (politicianFetchPromise) return politicianFetchPromise;
  politicianFetchPromise = (async () => {
    const payload = await apiGet("/api/politicians");
    applyPoliticians(payload.politicians || []);
    writePoliticiansCache(cachedPoliticians);
    return cachedPoliticians;
  })();
  try {
    return await politicianFetchPromise;
  } finally {
    politicianFetchPromise = null;
  }
}

async function fetchPromiseCards(forceRefresh = false, onCachedPaint = null) {
  // Stale-while-revalidate, same pattern as the politician list: paint a
  // slightly stale session cache immediately, then replace it with the
  // network result. A failed/warning refresh keeps the cached list.
  const cached = forceRefresh ? null : readPromiseCardsCache();
  if (cached) {
    cachedPromiseCards = cached.promises;
    candidateMap = new Map((cached.candidates || []).map((row) => [String(row.id), row]));
    if (cached.isFresh) return { fromCache: true, refreshFailed: false };
    if (onCachedPaint) onCachedPaint();
  }

  let payload;
  try {
    payload = await apiGet("/api/promises?fields=compact");
  } catch (error) {
    if (cached) return { fromCache: true, refreshFailed: true };
    throw error;
  }
  if (payload?.warning && cached) {
    return { fromCache: true, refreshFailed: true };
  }
  cachedPromiseCards = payload.promises || [];
  const candidates = payload.candidates || [];
  candidateMap = new Map(candidates.map((row) => [String(row.id), row]));
  writePromiseCardsCache({ candidates, promises: cachedPromiseCards });
  return { fromCache: false, refreshFailed: false };
}

function bindPoliticianPage() {
  const input = document.getElementById("politicianSearchInput");
  const election = document.getElementById("politicianElectionFilter");
  const party = document.getElementById("politicianPartyFilter");
  const sort = document.getElementById("politicianSortSelect");
  const scope = document.getElementById("politicianScopeFilter");
  const resetBtn = document.getElementById("politicianFilterResetBtn");
  const refreshBtn = document.getElementById("refreshPoliticiansBtn");
  const listEl = document.getElementById("politicianList");

  const renderFiltered = () => {
    const matched = filterPoliticians();
    updatePoliticianResultCount(matched.length);
    updatePoliticianScopeNote();
    renderPoliticians(matched);
  };

  const onFilterChange = () => {
    clearBrowseMessage();
    renderFiltered();
  };
  input?.addEventListener("input", debounce(onFilterChange, 120));
  election?.addEventListener("change", onFilterChange);
  party?.addEventListener("change", onFilterChange);
  sort?.addEventListener("change", onFilterChange);
  scope?.addEventListener("change", onFilterChange);
  resetBtn?.addEventListener("click", () => {
    if (input) input.value = "";
    if (election) election.value = "";
    if (party) party.value = "";
    if (sort) sort.value = "name";
    if (scope) scope.value = "winners";
    renderFiltered();
    setBrowseMessage("검색 조건을 초기화했습니다.", "info");
  });

  listEl?.addEventListener("click", async (event) => {
    const reportButton = event.target.closest("button[data-action='report-candidate']");
    if (reportButton) {
      event.stopPropagation();
      try {
        const submitted = await reportTarget({ candidateId: reportButton.getAttribute("data-id") }, reportButton);
        if (submitted) setBrowseMessage("신고가 접수되었습니다.", "success");
      } catch (error) {
        setBrowseMessage(error.message || "신고 처리 실패", "error");
      }
      return;
    }

    // Let real links keep native keyboard and modifier-click behavior.
    if (event.defaultPrevented || event.target.closest("a, button, input, select, textarea")) return;
    const card = event.target.closest(".politician-card");
    if (!card) return;
    const candidateId = normalizeCandidateId(card.getAttribute("data-candidate-id"));
    if (!candidateId) {
      setBrowseMessage("정치인 ID를 확인할 수 없습니다. 목록을 새로고침해 주세요.", "error");
      return;
    }
    window.location.href = `/politicians/${encodeURIComponent(candidateId)}`;
  });

  // Overview rows power the election -> all-candidates view and the
  // winner check. Paint from cache when present and refresh in the
  // background; the list itself never waits on this slower API.
  const loadOverview = async () => {
    const cachedOverview = readOverviewCache();
    if (cachedOverview) {
      cachedOverviewRows = cachedOverview.rows;
      populatePoliticianElectionFilter();
      renderFiltered();
      if (cachedOverview.isFresh) return;
    }
    try {
      await fetchOverviewRows();
      populatePoliticianElectionFilter();
      renderFiltered();
    } catch (_err) {
      // Election view falls back to latest-election labels.
    }
  };

  const refresh = async (forceNetwork = false) => {
    // Stale-while-revalidate: paint the session cache immediately, then
    // replace it with the network result. The politicians API can take
    // seconds, so revisits should not sit on a skeleton.
    const cached = forceNetwork ? null : readPoliticiansCache();
    if (cached) {
      applyPoliticians(cached.politicians);
      populatePoliticianElectionFilter();
      populatePoliticianPartyFilter();
      renderFiltered();
    } else if (!cachedPoliticians.length) {
      renderBrowseSkeleton("politicianList", "정치인 목록을 불러오는 중입니다...");
    }
    try {
      await fetchPoliticians();
      populatePoliticianElectionFilter();
      populatePoliticianPartyFilter();
      renderFiltered();
      setBrowseMessage("정치인 목록을 불러왔습니다.", "success");
    } catch (error) {
      if (cached) {
        // Keep the cached list on screen; a failed background refresh
        // should not blank a usable page.
        setBrowseMessage("저장된 정치인 목록을 표시 중입니다. 최신 정보를 불러오지 못했습니다.", "info");
      } else {
        if (!cachedPoliticians.length) {
          renderPoliticians([]);
        }
        setBrowseMessage(error.message || "정치인 조회 실패", "error");
      }
    }
  };

  refreshBtn?.addEventListener("click", () => refresh(true));
  refresh();
  loadOverview();
}

function bindPromisePage() {
  const input = document.getElementById("promiseSearchInput");
  const candidate = document.getElementById("promiseCandidateFilter");
  const office = document.getElementById("promiseOfficeFilter");
  const election = document.getElementById("promiseElectionFilter");
  const party = document.getElementById("promisePartyFilter");
  const category = document.getElementById("promiseCategoryFilter");
  const status = document.getElementById("promiseStatusFilter");
  const sort = document.getElementById("promiseSortSelect");
  const scope = document.getElementById("promiseScopeFilter");
  const resetBtn = document.getElementById("promiseFilterResetBtn");
  const moreBtn = document.getElementById("promiseMoreBtn");
  const listEl = document.getElementById("promiseList");

  const renderFiltered = (resetVisible = false) => {
    if (resetVisible) promiseVisibleCount = PROMISE_PAGE_SIZE;
    const matched = filterPromiseCards();
    const rows = matched.slice(0, promiseVisibleCount);
    updatePromiseResultCount(matched.length, rows.length);
    updatePromiseScopeNote();
    renderPromises(rows);
    if (moreBtn) {
      const remaining = matched.length - rows.length;
      moreBtn.hidden = remaining <= 0;
      if (remaining > 0) {
        moreBtn.textContent = `더보기 (${Math.min(PROMISE_PAGE_SIZE, remaining)}개 더 · 남은 공약 ${remaining}개)`;
      }
    }
    savePromiseListState();
  };

  // Any new filter/sort interaction dismisses the previous notice
  // (e.g. the "필터를 초기화했습니다" message) and restarts paging.
  const onFilterChange = () => {
    clearBrowseMessage();
    // Topic counts follow the scope, so rebuild them before rendering.
    populateCategoryFilter();
    renderFiltered(true);
  };
  input?.addEventListener("input", debounce(onFilterChange, 120));
  candidate?.addEventListener("change", onFilterChange);
  office?.addEventListener("change", onFilterChange);
  election?.addEventListener("change", onFilterChange);
  party?.addEventListener("change", onFilterChange);
  category?.addEventListener("change", onFilterChange);
  status?.addEventListener("change", onFilterChange);
  sort?.addEventListener("change", onFilterChange);
  scope?.addEventListener("change", onFilterChange);
  moreBtn?.addEventListener("click", () => {
    promiseVisibleCount += PROMISE_PAGE_SIZE;
    renderFiltered();
  });
  resetBtn?.addEventListener("click", () => {
    if (input) input.value = "";
    if (candidate) candidate.value = "";
    if (office) office.value = "";
    if (election) election.value = "";
    if (party) party.value = "";
    if (category) category.value = "";
    if (status) status.value = "";
    if (sort) sort.value = "recent";
    if (scope) scope.value = "winners";
    populateCategoryFilter();
    renderFiltered(true);
    setBrowseMessage("검색 조건을 초기화했습니다. 당선자 공약부터 표시합니다.", "info");
  });

  listEl?.addEventListener("click", async (event) => {
    const reportButton = event.target.closest("button[data-action='report-pledge']");
    if (reportButton) {
      event.stopPropagation();
      try {
        const submitted = await reportTarget({ pledgeId: reportButton.getAttribute("data-id") }, reportButton);
        if (submitted) setBrowseMessage("신고가 접수되었습니다.", "success");
      } catch (error) {
        setBrowseMessage(error.message || "신고 처리 실패", "error");
      }
      return;
    }

    const card = event.target.closest(".promise-card.clickable");
    if (!card) return;
    if (event.defaultPrevented) return;
    if (event.target.closest("a")) {
      savePromiseListState();
      return; // Native link activation (including opening a new tab).
    }
    if (event.target.closest("button, input, select, textarea")) return;
    const candidateId = normalizeCandidateId(card.getAttribute("data-candidate-id"));
    if (!candidateId) {
      setBrowseMessage("정치인 연결 정보가 누락되었습니다. 다른 공약을 선택해 주세요.", "error");
      return;
    }

    const candidateElectionId = card.getAttribute("data-candidate-election-id") || "";
    const pledgeId = card.getAttribute("data-pledge-id") || "";
    const query = new URLSearchParams();
    if (candidateElectionId) query.set("ce", candidateElectionId);
    if (pledgeId) query.set("pledge", pledgeId);
    const suffix = query.toString() ? `?${query.toString()}` : "";

    savePromiseListState();
    if (pledgeId) {
      window.location.href = `/promises/${encodeURIComponent(pledgeId)}`;
      return;
    }
    window.location.href = `/politicians/${encodeURIComponent(candidateId)}${suffix}`;
  });

  const refresh = async () => {
    if (!cachedPromiseCards.length && !readPromiseCardsCache()) {
      renderBrowseSkeleton("promiseList", "공약 목록을 불러오는 중입니다...", 3);
    }
    try {
      const result = await fetchPromiseCards(false, () => {
        populateCandidateFilter();
        populateOfficeFilter();
        populateElectionFilter();
        populatePartyFilter();
        populateCategoryFilter();
        restorePromiseListState();
        renderFiltered();
      });
      populateCandidateFilter();
      populateOfficeFilter();
      populateElectionFilter();
      populatePartyFilter();
      populateCategoryFilter();
      const restoredState = restorePromiseListState();
      const navType = performance.getEntriesByType?.("navigation")?.[0]?.type;
      // A topic handed over from the home (?topic=주제) starts from a
      // clean slate: leftover 선거·정당·상태 filters from a previous
      // visit would silently shrink the result below the home count.
      // Back/forward navigation keeps the restored state instead, so
      // returning from a pledge detail does not lose the list context.
      const topicParam = new URLSearchParams(window.location.search).get("topic") || "";
      const topicEntry = Boolean(topicParam && promiseTopicGroup(topicParam) && category);
      if (topicEntry && navType !== "back_forward") {
        if (input) input.value = "";
        if (candidate) candidate.value = "";
        if (office) office.value = "";
        if (election) election.value = "";
        if (party) party.value = "";
        if (status) status.value = "";
        if (sort) sort.value = "recent";
        if (scope) scope.value = "winners";
        category.value = topicParam;
        promiseVisibleCount = PROMISE_PAGE_SIZE;
      }
      renderFiltered();
      if (restoredState && navType === "back_forward" && Number(restoredState.scrollY) > 0) {
        window.requestAnimationFrame(() => window.scrollTo(0, Number(restoredState.scrollY)));
      }
      // 표시 범위 안내는 히어로 문단에 이미 있으므로 같은 문구를 배너로 중복 표시하지 않는다.
      if (result?.refreshFailed) {
        setBrowseMessage("저장된 공약 목록을 표시 중입니다. 최신 정보를 불러오지 못했습니다.", "info");
      } else {
        clearBrowseMessage();
      }
    } catch (error) {
      if (!cachedPromiseCards.length) {
        renderPromises([]);
      }
      setBrowseMessage(error.message || "공약 조회 실패", "error");
    }
  };

  refresh();
}

document.addEventListener("DOMContentLoaded", () => {
  const path = window.location.pathname;
  if (path === "/politicians") bindPoliticianPage();
  else if (path === "/promises") bindPromisePage();
});

