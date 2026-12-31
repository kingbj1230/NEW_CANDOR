/* Complete, visibility-scoped public overview snapshots.
   The server remains the authority for every row and election visibility. */
(function () {
  "use strict";
  var FILTERED_PAGE = 200, GENERAL_PAGE = 500, MAX_PAGES = 50, FRESH = 90 * 1000, STALE = 10 * 60 * 1000;
  var pending = new Map();
  function scopeOf(value) {
    var text = String(value == null ? "" : value).trim().replace(/\s+/g, " ");
    return ["대통령", "대통령선거", "대통령 선거", "presidential", "president"].includes(text.toLowerCase()) ? "대통령" : text;
  }
  function visibility() {
    var ctx = window.APP_CONTEXT || {};
    var variant = String(ctx.overviewVisibility || "");
    // No cache when HTML has no verified scope or an inconsistent role.
    if (!variant || (variant === "admin") !== Boolean(ctx.isAdmin)) return "";
    return variant;
  }
  function keyFor(scope, variant) {
    return "progress_overview_cache_v20261231:" + encodeURIComponent(variant) + ":" + (scope ? "type:" + encodeURIComponent(scope) : "all");
  }
  function pageUrl(scope, offset) {
    return "/api/progress-overview?limit=" + (scope ? FILTERED_PAGE : GENERAL_PAGE) + "&offset=" + offset +
      (scope ? "&election_type=" + encodeURIComponent(scope) : "");
  }
  function read(scope) {
    var variant = visibility();
    if (!variant) return null;
    try {
      var box = JSON.parse(sessionStorage.getItem(keyFor(scopeOf(scope), variant)) || "null");
      var age = Date.now() - Number(box?.savedAt || 0);
      if (!box || age < 0 || age > STALE || !Array.isArray(box.rows) ||
          !Number.isInteger(box.total) || box.total !== box.rows.length) return null;
      return { rows: box.rows, total: box.total, isFresh: age <= FRESH, savedAt: box.savedAt };
    } catch (_err) { return null; }
  }
  function fetchAll(value) {
    var scope = scopeOf(value), variant = visibility(), key = keyFor(scope, variant);
    if (pending.has(key)) return pending.get(key);
    var job = (async function () {
      var rows = [], seen = new Set(), total = null, pageSize = scope ? FILTERED_PAGE : GENERAL_PAGE;
      for (var page = 0; page < MAX_PAGES; page += 1) {
        var offset = rows.length;
        var response = await fetch(pageUrl(scope, offset), {credentials: "include", headers: {Accept: "application/json"}});
        if (!response.ok) throw new Error("overview request failed");
        var data = await response.json();
        if (data?.warning || !Array.isArray(data?.rows) || !Number.isInteger(data.total) ||
            data.total < 0 || data.rows.length > pageSize || (data.offset != null && data.offset !== offset))
          throw new Error("incomplete overview response");
        if (total == null) total = data.total;
        if (data.total !== total) throw new Error("overview changed during pagination");
        for (var row of data.rows) {
          var id = String(row?.candidate_election_id ?? "");
          if (!id || seen.has(id)) throw new Error("duplicate or missing overview row");
          seen.add(id); rows.push(row);
        }
        if (rows.length > total) throw new Error("invalid overview total");
        if (rows.length === total) {
          // Re-check role/scope before publishing or caching a response.
          if (variant !== visibility()) throw new Error("overview visibility changed");
          var result = {rows: rows, total: total};
          if (variant) {
            try { sessionStorage.setItem(key, JSON.stringify({...result, savedAt: Date.now()})); } catch (_err) {}
          }
          return result;
        }
        if (data.rows.length === 0) throw new Error("overview ended before total");
      }
      throw new Error("overview page limit exceeded");
    })().finally(function () { pending.delete(key); });
    pending.set(key, job);
    return job;
  }
  window.CandoraOverview = {fetchAll: fetchAll, read: read, scopeOf: scopeOf, pageUrl: pageUrl};
})();
