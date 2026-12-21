let cachedPoliticians = [];
let cachedPromiseCards = [];
let candidateMap = new Map();
const PROMISE_CACHE_KEY = "promise_cards_cache_v20260325";
const PROMISE_CACHE_TTL_MS = 90 * 1000;
const POLITICIAN_CACHE_KEY = "politician_list_cache_v20261221";
const POLITICIAN_CACHE_TTL_MS = 90 * 1000;
// A slightly stale list is still useful for first paint while the network
// refresh runs; older than this we fall back to the skeleton + network path.
const POLITICIAN_CACHE_STALE_MS = 10 * 60 * 1000;
let politicianFetchPromise = null;
const PROMISE_LIST_STATE_KEY = "promise_list_state_v1";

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
    if (!savedAt || age < 0 || age > PROMISE_CACHE_TTL_MS) return null;
    const candidates = Array.isArray(parsed?.candidates) ? parsed.candidates : [];
    const promises = Array.isArray(parsed?.promises) ? parsed.promises : [];
    return { candidates, promises };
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
      electionId: document.getElementById("promiseElectionFilter")?.value || "",
      category: document.getElementById("promiseCategoryFilter")?.value || "",
      sort: document.getElementById("promiseSortSelect")?.value || "recent",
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
    setValue("promiseElectionFilter", state.electionId || "");
    setValue("promiseCategoryFilter", state.category || "");
    setValue("promiseSortSelect", state.sort || "recent");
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
  const text = Number.isInteger(n) ? String(n) : n.toFixed(1).replace(/\.0$/, "");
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

async function reportTarget({ candidateId = null, pledgeId = null }) {
  const reason = prompt("신고 사유를 입력해 주세요.", "부적합한 내용");
  if (reason === null) return;
  if (!reason.trim()) throw new Error("신고 사유를 입력해 주세요.");
  await apiPost("/api/report", {
    candidate_id: candidateId,
    pledge_id: pledgeId,
    reason: reason.trim(),
    report_type: "신고",
    reason_category: "콘텐츠 신고",
    target_url: window.location.href,
  });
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
        const party = escapeHtml(c.party || "-");
        const bioLine = [publicPosition, c.party].map((v) => String(v || "").trim()).filter(Boolean).join(" · ") || "-";
        const electionTitle = escapeHtml(formatPresidentialElectionTitle(c.election_title));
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
        <h3>${candidateName}</h3>
        <p class="bio">${escapeHtml(bioLine)}</p>
        <div class="politician-stats">
          <span><strong>${electionTitle}</strong> 최근 선거</span>
          <span><strong>${party}</strong> 정당 (최근 선거)</span>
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
    listEl.innerHTML = '<p class="empty">조건에 맞는 공약이 없습니다.</p>';
    return;
  }

  listEl.innerHTML = items
    .map((row) => {
      const candidateName = candidateMap.get(String(row.candidate_id))?.name || "정치인 정보 없음";
      const electionLine = `${row.election_type || "선거"} · ${formatPresidentialElectionTitle(row.election_title)} · ${toDateLabel(row.election_date)}`;
      const partyLine = `${row.party || "-"} · ${row.result || "-"} · 기호 ${row.candidate_number ?? "-"}`;
      const categoryInfo = splitCategory(row.category);
      const progressValue = progressText(row.progress_rate);
      const progressTitle = progressValue === "미평가" ? "미평가" : `이행률 ${progressValue}`;
      const progressWidth = progressPercent(row.progress_rate);
      const content = promiseSummaryText(row);
      const candidateId = escapeHtml(normalizeCandidateId(row.candidate_id));
      const candidateElectionId = escapeHtml(row.candidate_election_id || "");
      const pledgeId = escapeHtml(row.pledge_id || "");
      const ariaName = escapeHtml(`${candidateName} 공약 상세 보기`);

      return `
      <article
        class="promise-card clickable no-avatar"
        data-candidate-id="${candidateId}"
        data-candidate-election-id="${candidateElectionId}"
        data-pledge-id="${pledgeId}"
        role="button"
        tabindex="0"
        aria-label="${ariaName}"
      >
        <div class="promise-content">
          <p class="bio">${escapeHtml(candidateName)}</p>
          <h3 class="promise-name">${escapeHtml(row.promise_title || "제목 없음")}</h3>
          <p class="bio">${escapeHtml(electionLine)}</p>
          <p class="bio">${escapeHtml(partyLine)}</p>
          ${content ? `<p class="promise-summary">${escapeHtml(content)}</p>` : ""}

          <div class="promise-progress-row" title="${escapeHtml(progressTitle)}">
            <div class="promise-progress-track"><span style="width:${progressWidth}%;"></span></div>
            <span class="promise-progress-value">${escapeHtml(progressValue)}</span>
          </div>

          <div class="promise-meta">
            <span class="category">${escapeHtml(categoryInfo.primary)}</span>
            ${categoryInfo.secondary ? `<span class="category-sub">${escapeHtml(categoryInfo.secondary)}</span>` : ""}
          </div>

          <div class="card-actions-row">
            <button type="button" class="report-btn" data-action="report-pledge" data-id="${pledgeId}">신고</button>
          </div>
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
  const { keyword, election, party, sort } = getPoliticianFilterValues();
  const filtered = cachedPoliticians.filter((c) => {
    const keywordMatched = !keyword || [c.name, c.party, getPublicPositionLabel(c)]
      .some((v) => String(v || "").toLowerCase().includes(keyword));
    // party / election_title come from each politician's most recent
    // election link (see apply_candidate_latest_fields), so these filters
    // are "latest election" filters, not current-party filters.
    const electionMatched = !election || politicianElectionLabel(c) === election;
    const partyMatched = !party || String(c.party || "").trim() === party;
    return keywordMatched && electionMatched && partyMatched;
  });
  return sortPoliticians(filtered, sort);
}

function updatePoliticianResultCount(matchedCount) {
  const el = document.getElementById("politicianResultCount");
  if (!el) return;
  el.textContent = `전체 ${cachedPoliticians.length}명 중 ${matchedCount}명 표시`;
}

function populatePoliticianElectionFilter() {
  const select = document.getElementById("politicianElectionFilter");
  if (!select) return;
  const current = select.value;
  const rows = Array.from(
    new Map(
      cachedPoliticians
        .map((row) => {
          const label = politicianElectionLabel(row);
          if (!label || label === "선거 정보 없음") return null;
          return [label, { label, year: politicianElectionYear(row) }];
        })
        .filter(Boolean)
    ).values()
  ).sort((a, b) => b.year - a.year || a.label.localeCompare(b.label, "ko"));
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
    electionId: document.getElementById("promiseElectionFilter")?.value || "",
    category: document.getElementById("promiseCategoryFilter")?.value || "",
    sort: document.getElementById("promiseSortSelect")?.value || "recent",
  };
}

function hasActivePromiseFilters() {
  const v = getPromiseFilterValues();
  return Boolean(v.keyword || v.candidateId || v.electionId || v.category);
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
  const { keyword, candidateId, electionId, category, sort } = getPromiseFilterValues();
  const filtered = cachedPromiseCards.filter((row) => {
    const candidateName = candidateMap.get(String(row.candidate_id))?.name || "";
    const categoryInfo = splitCategory(row.category);
    const keywordMatched = !keyword || [row.promise_title, candidateName].some((v) => String(v || "").toLowerCase().includes(keyword));
    const candidateMatched = !candidateId || String(row.candidate_id || "") === String(candidateId);
    const electionMatched = !electionId || String(row.election_id || "") === String(electionId);
    const categoryMatched = !category || String(categoryInfo.primary || "") === category;
    return keywordMatched && candidateMatched && electionMatched && categoryMatched;
  });

  return sortPromiseCards(filtered, sort);
}

function updatePromiseResultCount(matchedCount, shownCount) {
  const el = document.getElementById("promiseResultCount");
  if (!el) return;
  el.textContent = `전체 ${cachedPromiseCards.length}개 · 조건에 맞는 공약 ${matchedCount}개 중 ${shownCount}개 표시`;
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

function populateCategoryFilter() {
  const select = document.getElementById("promiseCategoryFilter");
  if (!select) return;
  const current = select.value;

  const categories = Array.from(
    new Set(
      cachedPromiseCards
        .map((row) => splitCategory(row.category).primary)
        .map((v) => String(v || "").trim())
        .filter(Boolean)
    )
  ).sort((a, b) => a.localeCompare(b, "ko"));

  select.innerHTML = '<option value="">전체 카테고리</option>' + categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  if (current && categories.includes(current)) select.value = current;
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

async function fetchPromiseCards(forceRefresh = false) {
  if (!forceRefresh) {
    const cached = readPromiseCardsCache();
    if (cached) {
      cachedPromiseCards = cached.promises;
      candidateMap = new Map((cached.candidates || []).map((row) => [String(row.id), row]));
      return;
    }
  }

  const payload = await apiGet("/api/promises");
  cachedPromiseCards = payload.promises || [];
  const candidates = payload.candidates || [];
  candidateMap = new Map(candidates.map((row) => [String(row.id), row]));
  writePromiseCardsCache({ candidates, promises: cachedPromiseCards });
}

function bindPoliticianPage() {
  const input = document.getElementById("politicianSearchInput");
  const election = document.getElementById("politicianElectionFilter");
  const party = document.getElementById("politicianPartyFilter");
  const sort = document.getElementById("politicianSortSelect");
  const resetBtn = document.getElementById("politicianFilterResetBtn");
  const refreshBtn = document.getElementById("refreshPoliticiansBtn");
  const listEl = document.getElementById("politicianList");

  const renderFiltered = () => {
    const matched = filterPoliticians();
    updatePoliticianResultCount(matched.length);
    renderPoliticians(matched);
  };

  input?.addEventListener("input", debounce(renderFiltered, 120));
  election?.addEventListener("change", renderFiltered);
  party?.addEventListener("change", renderFiltered);
  sort?.addEventListener("change", renderFiltered);
  resetBtn?.addEventListener("click", () => {
    if (input) input.value = "";
    if (election) election.value = "";
    if (party) party.value = "";
    if (sort) sort.value = "name";
    renderFiltered();
    setBrowseMessage("검색 조건을 초기화했습니다.", "info");
  });

  listEl?.addEventListener("click", async (event) => {
    const reportButton = event.target.closest("button[data-action='report-candidate']");
    if (reportButton) {
      event.stopPropagation();
      try {
        await reportTarget({ candidateId: reportButton.getAttribute("data-id") });
        await fetchPoliticians();
        populatePoliticianElectionFilter();
        populatePoliticianPartyFilter();
        renderFiltered();
        setBrowseMessage("신고가 접수되었습니다.", "success");
      } catch (error) {
        setBrowseMessage(error.message || "신고 처리 실패", "error");
      }
      return;
    }

    const card = event.target.closest(".politician-card");
    if (!card) return;
    const candidateId = normalizeCandidateId(card.getAttribute("data-candidate-id"));
    if (!candidateId) {
      setBrowseMessage("정치인 ID를 확인할 수 없습니다. 목록을 새로고침해 주세요.", "error");
      return;
    }
    window.location.href = `/politicians/${encodeURIComponent(candidateId)}`;
  });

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
}

function bindPromisePage() {
  const input = document.getElementById("promiseSearchInput");
  const candidate = document.getElementById("promiseCandidateFilter");
  const election = document.getElementById("promiseElectionFilter");
  const category = document.getElementById("promiseCategoryFilter");
  const sort = document.getElementById("promiseSortSelect");
  const resetBtn = document.getElementById("promiseFilterResetBtn");
  const listEl = document.getElementById("promiseList");

  const renderFiltered = () => {
    const matched = filterPromiseCards();
    const rows = matched.slice(0, 10);
    updatePromiseResultCount(matched.length, rows.length);
    renderPromises(rows);
    savePromiseListState();
  };

  input?.addEventListener("input", debounce(renderFiltered, 120));
  candidate?.addEventListener("change", renderFiltered);
  election?.addEventListener("change", renderFiltered);
  category?.addEventListener("change", renderFiltered);
  sort?.addEventListener("change", renderFiltered);
  resetBtn?.addEventListener("click", () => {
    if (input) input.value = "";
    if (candidate) candidate.value = "";
    if (election) election.value = "";
    if (category) category.value = "";
    if (sort) sort.value = "recent";
    renderFiltered();
    setBrowseMessage("검색 조건을 초기화했습니다. 최근 선거 공약부터 표시합니다.", "info");
  });

  listEl?.addEventListener("click", async (event) => {
    const reportButton = event.target.closest("button[data-action='report-pledge']");
    if (reportButton) {
      event.stopPropagation();
      try {
        await reportTarget({ pledgeId: reportButton.getAttribute("data-id") });
        await fetchPromiseCards(true);
        populateCandidateFilter();
        populateElectionFilter();
        populateCategoryFilter();
        renderFiltered();
        setBrowseMessage("신고가 접수되었고 숨김 처리되었습니다.", "success");
      } catch (error) {
        setBrowseMessage(error.message || "신고 처리 실패", "error");
      }
      return;
    }

    const card = event.target.closest(".promise-card.clickable");
    if (!card) return;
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
    window.location.href = `/politicians/${encodeURIComponent(candidateId)}${suffix}`;
  });

  listEl?.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    if (event.target.closest("button, a, input, select, textarea")) return;
    const card = event.target.closest(".promise-card.clickable");
    if (!card) return;
    event.preventDefault();
    card.click();
  });

  const refresh = async () => {
    if (!cachedPromiseCards.length) {
      renderBrowseSkeleton("promiseList", "공약 목록을 불러오는 중입니다...", 3);
    }
    try {
      await fetchPromiseCards();
      populateCandidateFilter();
      populateElectionFilter();
      populateCategoryFilter();
      const restoredState = restorePromiseListState();
      renderFiltered();
      const navType = performance.getEntriesByType?.("navigation")?.[0]?.type;
      if (restoredState && navType === "back_forward" && Number(restoredState.scrollY) > 0) {
        window.requestAnimationFrame(() => window.scrollTo(0, Number(restoredState.scrollY)));
      }
      setBrowseMessage("최근 선거 공약부터 표시됩니다. 검색과 필터로 좁혀 보세요.", "info");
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

