import assert from "node:assert/strict";
import { matchNotice, replyFromNotice } from "./noticeReply.ts";

const chat = (key, title, group = false) => ({ key, title, group });
const ama = { name: "Ama Owusu", lookup: "", number: "233241234567" };

// Exact name, or the same number written another way; never a part of a name, never a group.
assert.deepEqual(matchNotice([chat("a", "ama owusu")], ama), { kind: "one", key: "a" });
assert.deepEqual(matchNotice([chat("a", "+233 24 123 4567")], ama), { kind: "one", key: "a" });
assert.deepEqual(matchNotice([chat("a", "Ama")], ama), { kind: "none" });
assert.deepEqual(matchNotice([chat("a", "Ama Owusu", true)], ama), { kind: "none" });
assert.deepEqual(matchNotice([chat("a", "Kofi")], ama), { kind: "none" });
assert.deepEqual(matchNotice([], ama), { kind: "none" });
// Two of that name: the number picks one, or it is unsure.
assert.deepEqual(matchNotice([chat("a", "Ama Owusu"), chat("b", "0241234567")], ama), { kind: "one", key: "b" });
assert.equal(matchNotice([chat("a", "Ama Owusu"), chat("b", "Ama Owusu")], { name: "Ama Owusu", lookup: "", number: "" }).kind, "many");

function phone(chats, access = true) {
  const sent = [];
  return { sent, access: () => access, chats: async () => chats, reply: async (k, t) => { sent.push([k, t]); return "Replied"; } };
}
{
  const p = phone([chat("a", "Ama Owusu")]);
  assert.equal(await replyFromNotice(p, "whatsapp", ama, "On my way"), "Replied");
  assert.deepEqual(p.sent, [["a", "On my way"]]);
}
{
  const p = phone([chat("a", "Ama Owusu")], false); // notification access is off: the app opens as before
  assert.equal(await replyFromNotice(p, "whatsapp", ama, "x"), null);
  assert.deepEqual(p.sent, []);
}
{
  const p = phone([]);
  assert.equal(await replyFromNotice(p, "sms", ama, "x"), null);
}
{
  const p = phone([chat("a", "Ama Owusu"), chat("b", "Ama Owusu")]);
  assert.equal(await replyFromNotice(p, "sms", ama, "x"), null); // number known: the app opens at that number
  await assert.rejects(() => replyFromNotice(p, "sms", { name: "Ama Owusu", lookup: "", number: "" }, "x"), /More than one chat/);
  assert.deepEqual(p.sent, []);
}
console.log("noticeReply: all passed");
