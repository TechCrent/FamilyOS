import assert from "node:assert/strict";
import { appIsChosen, APP_GROUPS, groupApps, notificationsToSend, suggestedApps } from "./notifications.ts";

const now = Date.now();
const n = (app, who, text, ago = 1000) => ({ app, pkg: app, who, text, at: now - ago });
const all = [
  n("WhatsApp", "Mum", "Bring the blue cooler on Saturday", 5000),
  n("WhatsApp", "Kofi in Family Cousins", "Mum said 4pm", 9000),
  n("Gmail", "Jumia", "Your parcel arrives today", 2000),
  n("Telegram", "Telegram", "Login code: 48291. Do not give it to anyone."),
  n("Bank", "Your verification code", "739104"),
  n("WhatsApp", "Old", "From two days ago", 48 * 3600 * 1000),
];
const ask = (q) => notificationsToSend(all, { app: "", who: "", hours: 24, ...q }, now).map((x) => x.text);

assert.deepEqual(ask({}), ["Your parcel arrives today", "Bring the blue cooler on Saturday", "Mum said 4pm"]);
assert.deepEqual(ask({ app: "whatsapp" }), ["Bring the blue cooler on Saturday", "Mum said 4pm"]);
assert.deepEqual(ask({ app: "WhatsApp", who: "kofi" }), ["Mum said 4pm"]);
assert.deepEqual(ask({ who: "jumia" }), ["Your parcel arrives today"]);
assert.deepEqual(ask({ app: "Instagram" }), []);
const cut = notificationsToSend(Array.from({ length: 900 }, (_, i) => n("A", "B", "x".repeat(900), i)), { app: "", who: "", hours: 24 }, now);
assert.equal(cut.length, 200);
assert.equal(cut[0].text.length, 400);
assert.equal("pkg" in cut[0], false);

const phone = [{ pkg: "com.whatsapp", name: "WhatsApp" }, { pkg: "com.instagram.android", name: "Instagram" },
  { pkg: "com.mtngh.mymtn", name: "MyMTN" }, { pkg: "com.some.game", name: "A Game" }];
assert.deepEqual(suggestedApps(phone), ["com.whatsapp", "com.mtngh.mymtn"]);
assert.deepEqual(groupApps(phone).map((g) => g.id), ["chats", "money", "social", "other"]);
assert.equal(appIsChosen("whatsapp", phone), true);
assert.equal(appIsChosen("", []), true);
assert.equal(appIsChosen("TikTok", phone), false);
const listed = APP_GROUPS.flatMap((g) => g.apps);
assert.equal(new Set(listed).size, listed.length, "an app is in two groups");

console.log("notifications: all passed");
