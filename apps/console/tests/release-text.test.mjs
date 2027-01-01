import assert from "node:assert/strict";
import test from "node:test";
import { readReleaseText } from "../src/lib/releaseText.ts";

const utf8 = (s) => new TextEncoder().encode(s);

test("a text file's words are read, with Windows line ends and marks tidied", () => {
  assert.deepEqual(readReleaseText("notes.TXT", utf8("\uFEFFNew things\r\n- Kofi’s fix\r\n")), { text: "New things\n- Kofi’s fix" });
});

test("a file Notepad saved as Unicode is read too", () => {
  const body = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from("Ghana ₵", "utf16le")]);
  assert.deepEqual(readReleaseText("a.txt", new Uint8Array(body)), { text: "Ghana ₵" });
});

test("anything else is refused with a reason", () => {
  assert.match(readReleaseText("app.apk", utf8("x")).error, /\.txt/);
  assert.match(readReleaseText("a.txt", utf8("  \r\n")).error, /empty/);
  assert.match(readReleaseText("a.txt", utf8("x".repeat(3001))).error, /too long/);
  assert.match(readReleaseText("a.txt", new Uint8Array(70_000)).error, /too long/);
  assert.match(readReleaseText("a.txt", new Uint8Array([0x50, 0x4b, 0xc3, 0x28])).error, /read as text/);
  assert.deepEqual(readReleaseText("a.txt", utf8("x".repeat(3000))), { text: "x".repeat(3000) });
});
