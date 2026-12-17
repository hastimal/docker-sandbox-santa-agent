/* Pure game logic: no DOM. Shared by the browser (window.SantaLogic) and Node tests. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.SantaLogic = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Game score is for fun only; it is NOT an operational metric.
  const SCORE = { delivered: 10, retry: -2, failed: -10 };

  const FAILURE_BANNERS = {
    rate_limited: { icon: "💥", text: "429 RATE LIMITED", cls: "rate" },
    timeout: { icon: "⏱", text: "TIMEOUT", cls: "timeout" },
    service_unavailable: { icon: "🚚💥", text: "SERVICE UNAVAILABLE", cls: "outage" },
    delivery_error: { icon: "💥", text: "DELIVERY ERROR", cls: "outage" },
  };

  const WEATHER_ICONS = { clear: "☀️", rain: "🌧", windy: "💨", snow: "🌨", snowstorm: "❄️", blizzard: "❄️" };

  /** Score change for one processed gift, from the backend result. */
  function scoreForGift(result) {
    let s = result.retries * SCORE.retry;
    s += result.delivered ? SCORE.delivered : SCORE.failed;
    return s;
  }

  function weatherIcon(condition) {
    return WEATHER_ICONS[String(condition || "").toLowerCase()] || "🌤";
  }

  /**
   * Turn one backend gift result into an ordered list of animation steps.
   * Every step comes from a field the sandbox returned; nothing is invented.
   */
  function animationSteps(result) {
    const steps = [];
    const inv = result.inventory;
    const wx = result.weather;
    steps.push({ kind: "inventory", ok: inv.available, text: inv.available ? "📦 in stock" : "📦 EMPTY", code: inv.code });
    if (!inv.available) {
      steps.push({ kind: "fail", code: result.reason, text: "❌ " + result.reason });
      return steps;
    }
    if (wx.chaos.indexOf("latency") >= 0) steps.push({ kind: "slow", text: "🐢 SLOW WEATHER API" });
    steps.push({ kind: "weather", ok: wx.safe, icon: weatherIcon(wx.condition), text: wx.condition, code: wx.code });
    if (!wx.safe) {
      steps.push({ kind: "storm", text: "DELIVERY BLOCKED" });
      steps.push({ kind: "fail", code: result.reason, text: "❌ " + result.reason });
      return steps;
    }
    result.attempts.forEach(function (a, i) {
      if (a.success) {
        steps.push({ kind: "deliver", attempt: a.attempt, text: "🎁 → 🏠" });
      } else {
        const b = FAILURE_BANNERS[a.status] || { icon: "💥", text: String(a.status).toUpperCase(), cls: "outage" };
        steps.push({ kind: "attempt-fail", attempt: a.attempt, code: a.status, icon: b.icon, text: b.text, cls: b.cls });
        if (i < result.attempts.length - 1) steps.push({ kind: "retry", attempt: a.attempt, text: "🔄 retry " + (i + 1) });
      }
    });
    if (result.delivered) {
      steps.push({ kind: "success", text: result.retries ? "✅ delivered after " + result.retries + (result.retries === 1 ? " retry" : " retries") : "✅ delivered" });
    } else {
      steps.push({ kind: "fail", code: result.reason, text: "❌ " + result.reason });
    }
    return steps;
  }

  function percent(v) {
    return v === null || v === undefined ? "–" : v + "%";
  }

  function completionTitle(scenario) {
    return scenario === "christmas-chaos" ? "🎄 CHRISTMAS MISSION COMPLETE" : "🎅 MISSION COMPLETE";
  }

  /** Grafana Explore URL that opens one trace in Tempo. */
  function traceUrl(grafana, traceId) {
    const pane = { datasource: "tempo", queries: [{ refId: "A", datasource: { type: "tempo", uid: "tempo" }, queryType: "traceql", query: traceId }], range: { from: "now-1h", to: "now" } };
    return grafana + "/explore?schemaVersion=1&orgId=1&panes=" + encodeURIComponent(JSON.stringify({ a: pane }));
  }

  return { SCORE, scoreForGift, animationSteps, weatherIcon, percent, completionTitle, traceUrl };
});
