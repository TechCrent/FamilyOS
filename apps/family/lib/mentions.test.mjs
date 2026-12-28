import assert from "node:assert/strict";
import { insertMention, linkParts, mentionAt, mentionParts, suggest } from "./mentions.ts";

assert.deepEqual(mentionAt("hi @kw", 6), { start: 3, query: "kw" });
assert.deepEqual(mentionAt("@", 1), { start: 0, query: "" });
assert.equal(mentionAt("email ada@x", 11), null, "an email isn't a mention");
assert.equal(mentionAt("hi @kw there", 12), null, "the cursor has moved past it");

const done = insertMention("hi @kw", { start: 3, query: "kw" }, "kwame");
assert.deepEqual(done, { text: "hi @kwame ", cursor: 10 });
assert.equal(insertMention("@e and more", { start: 0, query: "e" }, "efua").text, "@efua and more");

assert.deepEqual(mentionParts("Hi @kofi and @yaw!", ["kofi"], false, "ada"), [
  { text: "Hi ", kind: "plain" },
  { text: "@kofi", kind: "mention" },
  { text: " and @yaw!", kind: "plain" },
], "only recorded mentions are highlighted");
assert.equal(mentionParts("@ada look", ["ada"], false, "ada")[0].kind, "me");
assert.equal(mentionParts("@everyone dinner", [], true, "ada")[0].kind, "me");
assert.equal(mentionParts("@all dinner", [], true, "ada")[0].kind, "me");
assert.equal(mentionParts("@all dinner", [], false, "ada")[0].kind, "plain", "a refused @all stays plain");
assert.equal(mentionParts("@everyone dinner", [], false, "ada")[0].kind, "plain", "a refused @everyone stays plain");
assert.deepEqual(mentionParts("mail ada@x.com", ["x"], false, null), [{ text: "mail ada@x.com", kind: "plain" }]);

const people = [{ username: "kwame", name: "Kwame Appiah" }, { username: "efua", name: "Efua Mensah" }, { username: "akwasi", name: "Akwasi Boateng" }];
assert.deepEqual(suggest(people, "kw").map((p) => p.username), ["kwame", "akwasi"]);
assert.deepEqual(suggest(people, "mens").map((p) => p.username), ["efua"]);
assert.equal(suggest(people, "").length, 3);

assert.deepEqual(linkParts("no links here"), [{ text: "no links here" }]);
assert.deepEqual(linkParts("See https://www.example.com/."), [{ text: "See " }, { text: "example.com", url: "https://www.example.com/" }, { text: "." }]);
const long = `https://example.com/${"a".repeat(80)}?x=1`;
assert.deepEqual(linkParts(long), [{ text: `example.com/${"a".repeat(24)}…`, url: long }]);
const host = `${"sub.".repeat(12)}example.com`;
assert.ok(linkParts(`https://${host}/page`)[0].text.startsWith(host), "the site is never cut short");
assert.deepEqual(linkParts("https://bank.com@evil.com/x"), [{ text: "https://bank.com@evil.com/x" }], "a disguised address isn't a link");
assert.deepEqual(linkParts("javascript:alert(1)"), [{ text: "javascript:alert(1)" }]);
assert.equal(linkParts("(https://a.com/b)")[1].url, "https://a.com/b");
assert.equal(linkParts("a https://a.com b https://b.com c").map((p) => p.text).join(""), "a a.com b b.com c");

console.log("mentions ok");
