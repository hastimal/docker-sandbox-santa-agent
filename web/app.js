/* Santa Delivery game: DOM + animations. All mission data comes from the API
   (the Santa workflow running inside Docker Sandbox); see game-logic.js. */
(function () {
  "use strict";
  const L = window.SantaLogic;
  const GRAFANA = "http://localhost:3000";
  const GAP = 260;          // px between stops
  const $ = (id) => document.getElementById(id);

  const game = { scenario: null, state: null, score: 0, busy: false, paused: false, index: 0 };

  // ---------- API ----------
  async function api(method, path, body) {
    const res = await fetch(path, {
      method, headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data;
  }

  // ---------- helpers ----------
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function waitWhilePaused() { while (game.paused) await sleep(100); }

  function log(lines) {
    const el = $("log");
    el.textContent += lines.join("\n") + "\n";
    el.scrollTop = el.scrollHeight;
  }

  async function banner(text, cls, ms) {
    await waitWhilePaused();
    const b = $("banner");
    b.className = "banner " + cls;
    b.textContent = text;
    requestAnimationFrame(() => b.classList.add("show"));
    await sleep(ms || 750);
    b.classList.remove("show");
    await sleep(150);
  }

  async function throwPackage(burst) {
    await waitWhilePaused();
    const p = $("package");
    p.style.left = (game.index * GAP + 30) + "px";
    p.className = "package";
    void p.offsetWidth;
    p.classList.add(burst ? "burst" : "fly");
    p.textContent = "🎁";
    await sleep(700);
  }

  function setMetric(id, value) {
    const el = $(id);
    const text = String(value);
    if (el.textContent !== text) {
      el.textContent = text;
      el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
    }
  }

  // ---------- rendering ----------
  function renderMetrics(s) {
    setMetric("m-delivered", s.delivered + "/" + s.planned);
    setMetric("m-failed", s.failed);
    setMetric("m-attempts", s.attempts);
    setMetric("m-retries", s.retries);
    setMetric("m-success", L.percent(s.success_rate));
    setMetric("m-chaos", s.chaos_injections);
    const n = s.next_gift;
    $("now").innerHTML = n
      ? `<b>${n.id}</b> → ${n.city}<br>${n.item} for ${n.recipient} <span class="hint">(${s.processed}/${s.planned} done)</span>`
      : "All gifts processed 🎉";
  }

  function renderScore(delta) {
    game.score += delta;
    const el = $("score");
    el.textContent = game.score;
    el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump");
  }

  function buildStops(stops) {
    const wrap = $("stops");
    wrap.innerHTML = "";
    stops.forEach((s, i) => {
      const d = document.createElement("div");
      d.className = "stop";
      d.id = "stop-" + i;
      d.style.left = (i * GAP + 120) + "px";
      d.innerHTML = `<div class="badge"></div><div class="house">${i % 3 === 2 ? "🏡" : "🏠"}</div><div class="label">${s.city} · ${s.id.replace("GIFT-", "#")}</div>`;
      wrap.appendChild(d);
    });
  }

  function moveTo(i) {
    // Santa parks just before stop i; the world scrolls to keep him on screen.
    game.index = i;
    $("santa").style.transform = `translateX(${i * GAP + 10}px)`;
    const sceneW = $("scene").clientWidth;
    const offset = Math.max(0, i * GAP + 120 - sceneW * 0.35);
    $("world").style.transform = `translateX(${-offset}px)`;
    document.querySelectorAll(".stop.current").forEach((e) => e.classList.remove("current"));
    const st = $("stop-" + i);
    if (st) st.classList.add("current");
  }

  function markStop(i, ok) {
    const st = $("stop-" + i);
    if (!st) return;
    st.classList.add("done", ok ? "ok" : "failed");
    st.querySelector(".badge").textContent = ok ? "✅" : "❌";
  }

  // ---------- animation of one real result ----------
  async function animate(result) {
    for (const step of L.animationSteps(result)) {
      switch (step.kind) {
        case "inventory":
          if (!step.ok) await banner("📦 EMPTY", "bad", 900);
          break;
        case "slow":
          await banner(step.text, "info", 700);
          break;
        case "weather":
          if (step.ok) await banner(step.icon + " " + step.text, "info", 450);
          break;
        case "storm":
          $("storm").classList.add("show");
          await banner("❄️ " + step.text, "bad", 1200);
          $("storm").classList.remove("show");
          break;
        case "attempt-fail":
          await throwPackage(true);
          await banner(step.icon + " " + step.text, step.cls, 850);
          break;
        case "retry":
          await banner(step.text, "retry", 550);
          break;
        case "deliver":
          await throwPackage(false);
          break;
        case "success":
          await banner(step.text, "ok", 650);
          break;
        case "fail":
          await banner(step.text, "bad", 900);
          break;
      }
    }
  }

  // ---------- game flow ----------
  async function start(scenario) {
    game.busy = true;
    try {
      $("complete").hidden = true;
      game.scenario = scenario;
      game.score = 0;
      $("score").textContent = "0";
      const s = await api("POST", "/api/mission/start", { scenario });
      game.state = s;
      buildStops(s.stops);
      moveTo(0);
      renderMetrics(s);
      log([`🎅 Mission started in Docker Sandbox — scenario ${s.scenario} (${s.planned} gifts). ${s.description}`]);
    } catch (e) {
      log(["⚠️  " + e.message]);
    } finally {
      game.busy = false;
    }
  }

  async function next() {
    if (game.busy || game.paused) return;
    if (!game.state) {               // first SPACE starts the mission with the selected scenario
      await start($("scenario").value);
      if (!game.state) return;
    }
    if (game.state.done) return;
    game.busy = true;
    $("intro").classList.remove("show");
    const i = game.state.processed;
    try {
      moveTo(i);                                     // Santa heads to the stop...
      const [res] = await Promise.all([api("POST", "/api/mission/next"), sleep(900)]);  // ...while the sandbox works
      await animate(res.gift);
      log(res.log);
      markStop(i, res.gift.delivered);
      renderScore(L.scoreForGift(res.gift));
      game.state = res.state;
      renderMetrics(res.state);                      // counters come from the backend state
      if (res.state.done) showComplete(res.state);
    } catch (e) {
      log(["⚠️  " + e.message]);
    } finally {
      game.busy = false;
    }
  }

  function showComplete(s) {
    $("complete-title").textContent = L.completionTitle(s.scenario);
    const rows = [["Planned", s.planned], ["Delivered", s.delivered], ["Failed", s.failed],
      ["Success Rate", L.percent(s.success_rate)], ["Delivery Attempts", s.attempts],
      ["Retries", s.retries], ["Chaos Injections", s.chaos_injections]];
    $("complete-table").innerHTML = rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("");
    $("complete-score").textContent = game.score;
    const link = $("trace-link");
    if (s.trace_id) { link.href = L.traceUrl(GRAFANA, s.trace_id); link.hidden = false; } else link.hidden = true;
    setTimeout(() => { $("complete").hidden = false; }, 600);
  }

  function togglePause() {
    if (!game.state) return;
    game.paused = !game.paused;
    document.body.classList.toggle("paused", game.paused);
    $("paused").classList.toggle("show", game.paused);
  }

  // ---------- setup ----------
  function makeSnow() {
    const snow = $("snow");
    for (let i = 0; i < 70; i++) {
      const f = document.createElement("div");
      f.className = "flake";
      f.textContent = Math.random() < 0.3 ? "❄" : "•";
      f.style.left = Math.random() * 100 + "%";
      f.style.fontSize = 6 + Math.random() * 12 + "px";
      f.style.animationDuration = 5 + Math.random() * 8 + "s";
      f.style.animationDelay = -Math.random() * 12 + "s";
      snow.appendChild(f);
    }
  }

  async function init() {
    makeSnow();
    try {
      const { scenarios, default: def } = await api("GET", "/api/scenarios");
      const sel = $("scenario");
      Object.keys(scenarios).forEach((name) => {
        const o = document.createElement("option");
        o.value = name; o.textContent = name; o.title = scenarios[name];
        sel.appendChild(o);
      });
      const wanted = new URLSearchParams(location.search).get("scenario");
      sel.value = scenarios[wanted] !== undefined ? wanted : def;
      log(["Connected to the Santa game API in Docker Sandbox.",
           "Choose a scenario, then press SPACE (or Start) to begin. Nothing runs until you do.", ""]);
    } catch (e) {
      log(["⚠️  Cannot reach the game API: " + e.message]);
    }
    $("start").addEventListener("click", (e) => { e.target.blur(); start($("scenario").value); });
    $("again").addEventListener("click", () => start(game.scenario || $("scenario").value));
    document.addEventListener("keydown", (e) => {
      if (e.target.tagName === "SELECT") return;
      if (e.code === "Space") { e.preventDefault(); next(); }
      else if (e.key === "r" || e.key === "R") { if (!game.busy) start(game.scenario || $("scenario").value); }
      else if (e.key === "p" || e.key === "P") togglePause();
    });
  }

  init();
})();
