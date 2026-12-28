import assert from "node:assert/strict";
import { itemWhen, pictureOf, thumbOf, restrictProblem, storyAbout, storyPreview } from "./history.ts";

assert.equal(itemWhen({ date: "1975-06-02", date_precision: "exact", date_text: "" }), "1975-06-02");
assert.equal(itemWhen({ date: "1975-01-01", date_precision: "year", date_text: "" }), "1975");
assert.equal(itemWhen({ date: "1970-03-01", date_precision: "month", date_text: "" }), "1970-03");
assert.equal(itemWhen({ date: "1970-01-01", date_precision: "estimated", date_text: "" }), "About 1970");
assert.equal(itemWhen({ date: null, date_precision: "exact", date_text: "Around the war" }), "Around the war");
assert.equal(itemWhen({ date: null, date_precision: "exact", date_text: "" }), "Undated");

assert.equal(pictureOf({ category: "photograph", file_available: true, document_id: "d1" }), "d1");
assert.equal(pictureOf({ category: "photograph", file_available: false, document_id: null }), null, "a file they may not open shows no picture");
assert.equal(pictureOf({ category: "letter", file_available: true, document_id: "d1" }), null);

const photo = { id: "p1", caption: "", position: 0, full_available: true };
assert.equal(thumbOf({ id: "i1", category: "photograph", file_available: true, document_id: "d1", photos: [photo] }), "/documents/d1/preview/");
assert.equal(thumbOf({ id: "i1", category: "letter", file_available: false, document_id: null, photos: [photo] }), "/families/archive/i1/photos/p1/");
assert.equal(thumbOf({ id: "i1", category: "letter", file_available: false, document_id: null, photos: [] }), null);

assert.equal(storyPreview("  Short   one "), "Short one");
assert.equal(storyPreview("a ".repeat(100), 20).endsWith("…"), true);
assert.equal(storyAbout({ person: "Esi", life_event: "Wedding" }), "Esi");
assert.equal(storyAbout({ person: null, life_event: "Wedding" }), "Wedding");
assert.ok(restrictProblem("too short"));
assert.equal(restrictProblem("This one is private."), null);
console.log("history ok");
