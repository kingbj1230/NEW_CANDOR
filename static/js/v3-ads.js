/* Candora v3 — AdSense clean in-flow slots.
   Only pushes units that the server actually rendered (ADSENSE_INPAGE=1 +
   slot ids). With the flag off there is no .adsbygoogle element on the page
   and this script does nothing (no blank gap, no request). */
(function () {
  "use strict";
  function init() {
    var units = document.querySelectorAll(".ad-slot .adsbygoogle");
    if (!units.length) return;
    window.adsbygoogle = window.adsbygoogle || [];
    for (var i = 0; i < units.length; i += 1) {
      try { window.adsbygoogle.push({}); } catch (_err) { /* AdSense script not loaded yet */ }
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
