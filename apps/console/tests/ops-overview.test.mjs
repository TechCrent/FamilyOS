import { test } from "node:test";
import assert from "node:assert/strict";
import { ago, cardLine, detailRows, money, overallLine, size, statusTone, uptimeRuns, countedHow } from "../src/lib/opsOverview.ts";

const card = (key, status, detail = {}) => ({ key, name: key, parts: [key], status, latency_ms: 3, detail, checked_at: null,
  uptime: { hours: [], percent: null } });

test("ago counts seconds, minutes, hours and days", () => {
  const now = new Date("2026-12-22T12:00:00Z");
  assert.equal(ago("2026-12-22T11:59:48Z", now), "12 s ago");
  assert.equal(ago("2026-12-22T11:55:00Z", now), "5 min ago");
  assert.equal(ago("2026-12-22T09:00:00Z", now), "3 h ago");
  assert.equal(ago("2026-12-19T12:00:00Z", now), "3 days ago");
  assert.equal(ago("2026-12-22T12:00:05Z", now), "just now");
  assert.equal(ago(null, now), "never");
});

test("money shows dollars, with the family's own currency when it set a rate", () => {
  assert.equal(money(2.15, null, null), "$2.15");
  assert.equal(money(2.15, 279.5, "KES"), "$2.15 · KES 279.50");
  assert.equal(money(2.15, 2.15, "USD"), "$2.15");
  assert.equal(money(null, null, "KES"), "—");
});

test("each card says its state in plain words", () => {
  assert.equal(cardLine(card("database", "ok", { pending_migrations: 0 })), "Answering");
  assert.equal(cardLine(card("database", "degraded", { pending_migrations: 2 })), "2 changes waiting");
  assert.equal(cardLine(card("worker", "ok", { workers: 1 })), "1 worker running");
  assert.equal(cardLine(card("storage", "ok", { free_mb: 41472, free_percent: 62 })), "40.5 GB free");
  assert.equal(cardLine(card("email", "ok", { sender: "smtp", sent_24h: 39, failed_24h: 0 })), "39 sent in 24 h");
  assert.equal(cardLine(card("email", "skipped", { sender: "none" })), "Not set up");
  assert.equal(cardLine(card("familyai", "ok", { answers_today: 12 })), "12 answers today");
  assert.equal(cardLine(card("redis", "down", { error: "ConnectionError" })), "Not answering");
  assert.equal(cardLine(card("console", "ok")), "Answering");
  assert.equal(cardLine(card("console", "degraded", { http_status: 404 })), "Error 404");
  assert.equal(cardLine(card("push", "ok", { sent_24h: 3, failed_24h: 1, last_failed: false })), "3 sent in 24 h");
  assert.equal(cardLine(card("push", "degraded", { sent_24h: 3, failed_24h: 1, last_failed: true })), "The last one didn't send");
  assert.equal(cardLine(card("familyai", "degraded", { last_error: "busy", answers_today: 4 })), "Couldn't answer last time");
});

test("the status bar names the state and where it runs", () => {
  const server = { label: "Running on our VPS", region: "Nairobi", environment: "production", version: "64ab0d7" };
  assert.equal(overallLine("ok", 0, server), "All systems working · Running on our VPS, Nairobi · version 64ab0d7");
  const local = { label: "On this computer", environment: "development" };
  assert.equal(overallLine("degraded", 2, local), "2 services need attention · On this computer (development)");
  assert.equal(overallLine("down", 1, local), "1 service needs attention · On this computer (development)");
});

test("tones follow the status", () => {
  assert.equal(statusTone("ok"), "ok");
  assert.equal(statusTone("degraded"), "warning");
  assert.equal(statusTone("down"), "danger");
  assert.equal(statusTone("skipped"), "muted");
  assert.equal(statusTone(null), "empty");
});

test("uptime hours merge into runs of the same state", () => {
  const hours = [null, null, "ok", "ok", "down", "ok"].map((status, i) => ({ at: `h${i}`, status }));
  assert.deepEqual(uptimeRuns(hours).map((r) => [r.status, r.length]), [[null, 2], ["ok", 2], ["down", 1], ["ok", 1]]);
});

test("details are in plain words and leave out what is technical or empty", () => {
  assert.deepEqual(detailRows({ free_mb: 412, total_mb: 2048, free_percent: 82, vendor: "x", error: "" }), [["Free", "412 MB"], ["Size", "2.0 GB"]]);
  assert.deepEqual(detailRows({ sender: "smtp", address_refused: false, sent_24h: 0 }), [["Sent through", "Your own mail server"], ["Sent in 24 h", "0"]]);
  assert.deepEqual(detailRows({ sender: "resend", address_refused: true }),
    [["Sent through", "Resend"], ["This server's address", "Refused by the email service"]]);
  assert.equal(size(1024), "1.0 GB");
});

test("a cost says how it is counted, or why it is missing", () => {
  const row = { key: "a", name: "Server", kind: "fixed", plan: "Pro", at_least: false, why: "", spent_usd: 20, spent_local: null, month_end_estimate_usd: 20, month_end_estimate_local: null };
  assert.equal(countedHow(row), "Set by you");
  assert.equal(countedHow({ ...row, at_least: true }), "Set by you: at least this, more with use");
  assert.equal(countedHow({ ...row, kind: "metered", questions: 3 }), "3 questions this month");
  assert.equal(countedHow({ ...row, why: "It couldn't be counted." }), "It couldn't be counted.");
});
