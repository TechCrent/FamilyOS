import assert from "node:assert/strict";
import test from "node:test";
import { detailsWords, googleAddUrl, insertExtras, usedWords } from "./calendarLinks.ts";

test("the Google button carries the webcal address", () => {
  assert.equal(googleAddUrl("webcal://x.test/a/feed/abc.ics"), "https://calendar.google.com/calendar/r?cid=webcal://x.test/a/feed/abc.ics");
});

test("words for a link's use and choice", () => {
  assert.equal(usedWords(null, () => "x"), "Not used yet");
  assert.equal(usedWords("2026-01-01T00:00:00Z", () => "2 hours ago"), "Last used 2 hours ago");
  assert.equal(detailsWords({ details: "busy" }), "Busy times only");
  assert.equal(detailsWords({ details: "full" }), "Full details");
});

test("a timed event goes to the phone's calendar as it is", () => {
  const extra = insertExtras({ title: "Dinner", starts_at: "2026-12-30T18:00:00Z", ends_at: "2026-12-30T20:00:00Z", location: "Osu" });
  assert.equal(extra.beginTime, Date.parse("2026-12-30T18:00:00Z"));
  assert.equal(extra.endTime, Date.parse("2026-12-30T20:00:00Z"));
  assert.equal(extra.eventLocation, "Osu");
  assert.equal(extra.allDay, undefined);
  assert.equal(extra.rrule, undefined);
});

test("an all-day event spans whole days, and a repeat is passed on", () => {
  const extra = insertExtras({ title: "Holiday", starts_at: "2026-12-30T00:00:00", ends_at: "2026-12-31T00:00:00", all_day: true, repeat: { frequency: "weekly", interval: 2, until: null } });
  assert.equal(extra.allDay, true);
  assert.equal(extra.beginTime, Date.UTC(2026, 11, 30));
  assert.ok(Number(extra.endTime) >= Number(extra.beginTime) + 86_400_000);
  assert.equal(extra.rrule, "FREQ=WEEKLY;INTERVAL=2");
});

test("the chosen days of the week are passed on", () => {
  const extra = insertExtras({ title: "Class", starts_at: "2026-12-30T18:00:00Z", ends_at: "2026-12-30T19:00:00Z", all_day: false, repeat: { frequency: "weekly", interval: 1, weekdays: [0, 2], until: null } });
  assert.equal(extra.rrule, "FREQ=WEEKLY;BYDAY=MO,WE");
});
