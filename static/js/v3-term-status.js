/* Display-only term/evaluation labels; never changes stored progress status. */
(function () {
  "use strict";
  function todayKst() {
    if (window.CandoraV3 && window.CandoraV3.todayKstDate) return window.CandoraV3.todayKstDate();
    return new Date(Date.now() + 9 * 60 * 60 * 1000).toISOString().slice(0, 10);
  }
  function validDate(value) {
    var text = String(value || "");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return "";
    var parsed = new Date(text + "T00:00:00Z");
    return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === text ? text : "";
  }
  function termState(termEnd, today) {
    var end = validDate(termEnd);
    var now = validDate(today || todayKst());
    if (!end || !now) return "unknown";
    return end < now ? "ended" : "ongoing";
  }
  function endedScoreLabel(score, evaluated, termEnd, today) {
    if (termState(termEnd, today) !== "ended") return "";
    if (!evaluated || score === null || score === undefined || score === "") return "미평가";
    var n = Number(score);
    if (!Number.isFinite(n) || n < 0 || n > 5) return "미평가";
    if (n === 5) return "완료";
    // Averages may have hundredths (not just half-point values); keep
    // ranges continuous without changing or rounding the stored score.
    if (n >= 3.5) return "상당 이행";
    if (n >= 1.5) return "부분 이행";
    return "미미·미이행";
  }
  window.CandoraTermStatus = {termState: termState, endedScoreLabel: endedScoreLabel};
})();
