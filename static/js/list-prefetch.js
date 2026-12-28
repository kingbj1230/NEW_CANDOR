// Warm the list-page session caches when the user shows intent to open a
// list page (hover / keyboard focus / touch start on a nav link), so the
// destination can paint from cache instead of waiting on a slow API.
// Deliberately no idle prefetch: /api/promises is ~600KB and the list APIs
// are the slowest endpoints, so only fetch on a clear navigation signal.
(function () {
  var TARGETS = {
    "/": [
      {
        api: "/api/progress-overview?limit=200&offset=0",
        cacheKey: "progress_overview_cache_v20261221",
        build: function (payload) {
          return { rows: Array.isArray(payload?.rows) ? payload.rows : [] };
        },
      },
      {
        api: "/api/politicians",
        cacheKey: "politician_list_cache_v20261222",
        build: function (payload) {
          return { politicians: Array.isArray(payload?.politicians) ? payload.politicians : [] };
        },
      },
      {
        api: "/api/promises?fields=compact",
        cacheKey: "promise_cards_cache_v20261222",
        build: function (payload) {
          return {
            candidates: Array.isArray(payload?.candidates) ? payload.candidates : [],
            promises: Array.isArray(payload?.promises) ? payload.promises : [],
          };
        },
      },
    ],
    "/politicians": {
      api: "/api/politicians",
      cacheKey: "politician_list_cache_v20261222",
      build: function (payload) {
        return { politicians: Array.isArray(payload?.politicians) ? payload.politicians : [] };
      },
    },
    "/progress": {
      api: "/api/progress-overview?limit=200&offset=0",
      cacheKey: "progress_overview_cache_v20261221",
      build: function (payload) {
        return { rows: Array.isArray(payload?.rows) ? payload.rows : [] };
      },
    },
    "/elections": {
      api: "/api/progress-overview?limit=200&offset=0",
      cacheKey: "progress_overview_cache_v20261221",
      build: function (payload) {
        return { rows: Array.isArray(payload?.rows) ? payload.rows : [] };
      },
    },
    "/promises": {
      api: "/api/promises?fields=compact",
      cacheKey: "promise_cards_cache_v20261222",
      build: function (payload) {
        return {
          candidates: Array.isArray(payload?.candidates) ? payload.candidates : [],
          promises: Array.isArray(payload?.promises) ? payload.promises : [],
        };
      },
    },
  };
  var FRESH_MS = 90 * 1000;
  var inFlight = new Set();

  function cacheIsFresh(cacheKey) {
    try {
      var raw = sessionStorage.getItem(cacheKey);
      if (!raw) return false;
      var savedAt = Number(JSON.parse(raw)?.savedAt || 0);
      var age = Date.now() - savedAt;
      return savedAt > 0 && age >= 0 && age <= FRESH_MS;
    } catch (_err) {
      return false;
    }
  }

  function prefetch(path) {
    var targets = TARGETS[path];
    if (!targets) return;
    (Array.isArray(targets) ? targets : [targets]).forEach(function (target) {
      prefetchTarget(path + ":" + target.cacheKey, target);
    });
  }

  function prefetchTarget(path, target) {
    if (inFlight.has(path) || cacheIsFresh(target.cacheKey)) return;
    inFlight.add(path);
    fetch(target.api, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (resp) {
        if (!resp.ok) throw new Error("prefetch failed");
        return resp.json();
      })
      .then(function (payload) {
        if (payload?.warning) return;
        try {
          var row = target.build(payload);
          row.savedAt = Date.now();
          sessionStorage.setItem(target.cacheKey, JSON.stringify(row));
        } catch (_err) {
          // Ignore cache write failures (quota/private mode).
        }
      })
      .catch(function () {
        // Prefetch is best-effort; the destination page loads normally.
      })
      .finally(function () {
        inFlight.delete(path);
      });
  }

  function onIntent(event) {
    var link = event.target.closest?.("a[href]");
    if (!link) return;
    var url;
    try {
      url = new URL(link.href, window.location.origin);
    } catch (_err) {
      return;
    }
    if (url.origin !== window.location.origin) return;
    if (url.pathname === window.location.pathname) return;
    prefetch(url.pathname);
  }

  document.addEventListener("mouseover", onIntent, { passive: true });
  document.addEventListener("focusin", onIntent);
  document.addEventListener("touchstart", onIntent, { passive: true });
})();
