import { test } from "node:test";
import assert from "node:assert/strict";
import { backupWord, everyText, jobLine, tiles } from "../src/lib/opsRecords.ts";

const now = new Date("2026-12-25T12:00:00Z");
const job = (state, more = {}) => ({ task: state, name: state, every_seconds: 300, state, last_run_at: "2026-12-25T11:58:00Z", error: "",
  runs_24h: 288, failures_24h: 0, ...more });
const records = (more = {}) => ({ summary: { jobs: [job("ok")], database: { applied: 9, waiting: [] },
  deployment: { label: "On this server", commit: "abc1234", started_at: "2026-12-25T09:00:00Z" } },
  backups: { recovery_not_demonstrated: true, results: [] }, incidents: [], releases: [], changes: [], access: [], equipment: [], ...more });
const line = (r) => Object.fromEntries(tiles(r, now).map((t) => [t.tab, [t.tone, t.line, t.more]]));

test("how often a job runs, in words", () => {
  assert.equal(everyText(60), "every minute");
  assert.equal(everyText(900), "every 15 minutes");
  assert.equal(everyText(43200), "every 12 hours");
  assert.equal(everyText(86400), "every day");
  assert.equal(everyText(null), "when needed");
});

test("a job's line says how often, when it last ran and what failed", () => {
  assert.equal(jobLine(job("ok"), now), "Runs every 5 minutes · last ran 2 min ago");
  assert.equal(jobLine(job("failed", { failures_24h: 2 }), now), "Runs every 5 minutes · last ran 2 min ago · 2 of 288 failed in 24 h");
  assert.equal(jobLine(job("never", { last_run_at: null, every_seconds: 86400 }), now), "Runs every day");
});

test("the tiles say how things are when all is well", () => {
  const t = line(records({ backups: { recovery_not_demonstrated: false, results: [
    { id: "1", kind: "database", status: "verified", started_at: "2026-12-24T12:00:00Z", finished_at: null }] } }));
  assert.deepEqual(t.jobs, ["ok", "All working", "1 job"]);
  assert.deepEqual(t.backups, ["ok", "Checked 1 day ago", "The database"]);
  assert.deepEqual(t.problems, ["ok", "None open", "0 solved"]);
  assert.deepEqual(t.versions, ["ok", "Running abc1234", "Started 3 h ago"]);
});

test("the tiles name what needs attention", () => {
  const r = records({ incidents: [{ status: "reported" }, { status: "reviewed" }], access: [{ status: "requested" }] });
  r.summary.jobs = [job("failed"), job("never"), job("ok")];
  r.summary.database.waiting = ["ops.0004"];
  const t = line(r);
  assert.deepEqual(t.jobs, ["danger", "1 failed", "1 not on time"]);
  assert.deepEqual(t.backups, ["warning", "None checked", "The database"]);
  assert.deepEqual(t.problems, ["danger", "1 open", "1 solved"]);
  assert.equal(t.versions[2], "1 database change waiting");
  assert.equal(t.equipment[2], "1 request to decide");
});

test("a backup's state in words", () => {
  assert.equal(backupWord({ status: "verified" }).word, "Checked");
  assert.equal(backupWord({ status: "failed" }).tone, "danger");
  assert.equal(backupWord({ status: "recorded" }).word, "Not checked");
});
