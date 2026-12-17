// Deterministic tests for web/game-logic.js, run with: node --test web/tests/
// Inputs are real API results from the christmas-chaos mission
// (tests/fixtures/christmas_chaos_steps.json, checked against the backend by tests/test_game.py).
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const L = require("../game-logic.js");
const steps = require(path.join(__dirname, "..", "..", "tests", "fixtures", "christmas_chaos_steps.json"));

const byId = Object.fromEntries(steps.map((s) => [s.gift.gift.id, s.gift]));
const kinds = (g) => L.animationSteps(g).map((s) => s.kind);

test("score rules", () => {
  assert.deepEqual(L.SCORE, { delivered: 10, retry: -2, failed: -10 });
  assert.equal(L.scoreForGift(byId["GIFT-001"]), 10);   // delivered first try
  assert.equal(L.scoreForGift(byId["GIFT-002"]), 6);    // 2 retries then delivered
  assert.equal(L.scoreForGift(byId["GIFT-009"]), -14);  // 2 retries then failed
  assert.equal(L.scoreForGift(byId["GIFT-011"]), -10);  // inventory failure
});

test("christmas-chaos total game score is deterministic", () => {
  const total = steps.reduce((sum, s) => sum + L.scoreForGift(s.gift), 0);
  assert.equal(total, 9 * 10 + 5 * -2 + 3 * -10); // 50
});

test("successful delivery animation", () => {
  assert.deepEqual(kinds(byId["GIFT-001"]), ["inventory", "weather", "deliver", "success"]);
});

test("rate limit: two failures, two retries, then delivered", () => {
  const s = L.animationSteps(byId["GIFT-002"]);
  assert.deepEqual(s.map((x) => x.kind), ["inventory", "weather", "attempt-fail", "retry", "attempt-fail", "retry", "deliver", "success"]);
  assert.equal(s[2].text, "429 RATE LIMITED");
  assert.equal(s[7].text, "✅ delivered after 2 retries");
});

test("timeout then delivered", () => {
  const s = L.animationSteps(byId["GIFT-006"]);
  assert.equal(s.find((x) => x.kind === "attempt-fail").text, "TIMEOUT");
  assert.equal(s.at(-1).text, "✅ delivered after 1 retry");
});

test("service unavailable exhausts retries", () => {
  const s = L.animationSteps(byId["GIFT-009"]);
  assert.equal(s.filter((x) => x.kind === "attempt-fail").length, 3);
  assert.equal(s.filter((x) => x.kind === "retry").length, 2);
  assert.equal(s.at(-1).text, "❌ service_unavailable");
});

test("unsafe weather blocks delivery", () => {
  assert.deepEqual(kinds(byId["GIFT-010"]), ["inventory", "weather", "storm", "fail"]);
  assert.equal(L.animationSteps(byId["GIFT-010"])[1].icon, "❄️");
});

test("empty inventory", () => {
  const s = L.animationSteps(byId["GIFT-011"]);
  assert.deepEqual(s.map((x) => x.kind), ["inventory", "fail"]);
  assert.equal(s[0].text, "📦 EMPTY");
});

test("slow weather is shown for injected latency", () => {
  assert.equal(kinds(byId["GIFT-008"])[1], "slow");
});

test("final state from the API matches the frozen results", () => {
  const last = steps.at(-1).state;
  assert.deepEqual(
    [last.delivered, last.failed, last.attempts, last.retries, last.chaos_injections, last.success_rate, last.done],
    [9, 3, 17, 5, 11, 75, true]);
});

test("helpers", () => {
  assert.equal(L.percent(null), "–");
  assert.equal(L.percent(75), "75%");
  assert.equal(L.completionTitle("christmas-chaos"), "🎄 CHRISTMAS MISSION COMPLETE");
  assert.equal(L.completionTitle("happy-path"), "🎅 MISSION COMPLETE");
  assert.match(L.traceUrl("http://localhost:3000", "abc"), /^http:\/\/localhost:3000\/explore\?.*abc/);
});
