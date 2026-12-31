/* Anonymous, public list-page analytics. No custom events or content IDs. */
(() => {
  "use strict";
  const publicPaths = new Set([
    "/", "/politicians", "/promises", "/elections", "/progress",
    "/scorecard", "/compare", "/methodology", "/hall-of-fame"
  ]);
  const validPath = /^\/(?:[A-Za-z0-9_-]+|_vercel\/insights)\/script\.js$/;
  function cleanPageview(event, origin) {
    if (!event || event.type !== "pageview" || typeof event.url !== "string") return null;
    try {
      const url = new URL(event.url);
      if (url.origin !== origin || url.username || url.password ||
          !publicPaths.has(url.pathname)) return null;
      return {type: "pageview", url: origin + url.pathname};
    } catch (_) {
      return null;
    }
  }
  function safeReferrer(referrer, origin) {
    if (!referrer) return true;
    try {
      const url = new URL(referrer);
      if (url.username || url.password || url.search || url.hash ||
          !["http:", "https:"].includes(url.protocol)) return false;
      return url.origin === origin ? publicPaths.has(url.pathname) : url.pathname === "/";
    } catch (_) {
      return false;
    }
  }
  function boot(win, doc, path) {
    if (typeof path !== "string" || !validPath.test(path) || !path.endsWith("/script.js")) return false;
    const loc = win.location;
    if (!publicPaths.has(loc.pathname) || loc.search || loc.hash ||
        (win.APP_CONTEXT && (win.APP_CONTEXT.userId || win.APP_CONTEXT.email)) ||
        win.navigator.globalPrivacyControl === true ||
        win.navigator.doNotTrack === "1" || win.doNotTrack === "1" ||
        !safeReferrer(doc.referrer, loc.origin)) return false;
    try {
      if (win.localStorage.getItem("va-disable")) return false;
    } catch (_) {
      // Storage may be blocked by a visitor's privacy settings: don't track.
      return false;
    }
    // This script is loaded only once by our template. Do not overwrite another
    // integration or risk double tracking if an existing SDK already runs.
    if (win.va) return false;
    win.va = function () { (win.vaq = win.vaq || []).push(arguments); };
    win.va("beforeSend", (event) => {
      try {
        if (win.localStorage.getItem("va-disable")) return null;
      } catch (_) { return null; }
      const current = win.location;
      if (current.search || current.hash || !publicPaths.has(current.pathname)) return null;
      return cleanPageview(event, loc.origin);
    });
    const tag = doc.createElement("script");
    tag.src = path;
    tag.defer = true;
    tag.referrerPolicy = "no-referrer";
    doc.head.appendChild(tag);
    return true;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = {cleanPageview, safeReferrer, boot};
  } else if (typeof document !== "undefined" && document.currentScript) {
    boot(window, document, document.currentScript.dataset.analyticsPath);
  }
})();
