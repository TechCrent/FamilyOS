import assert from "node:assert/strict";
import { findTarget, keepableLabel, looksFinal, recordStep, routeKey, worthKeeping } from "./routes.ts";

const el = (n, role, label, extra = {}) => ({ n, role, label, editable: false, password: false, checked: null, ...extra });
const task = { goal: "Play Highlife by Ama on Spotify", fill: ["Highlife"] };

// Control names are kept; names and words from the task are not (generic control words are).
assert.equal(keepableLabel("Search"), true);
assert.equal(keepableLabel("Play"), true);
assert.equal(keepableLabel("Ama"), false);
assert.equal(keepableLabel("Grandma Esi"), false); // never named in the task, still never kept
assert.equal(keepableLabel("New chat"), true);
assert.equal(keepableLabel("Highlife"), false);
assert.equal(keepableLabel("Ama Owusu 0244123456"), false);
assert.equal(keepableLabel("kofi@example.com"), false);
assert.equal(keepableLabel("A very long name for a button that goes on"), false);

// Typed words are kept as a blank's place only when the task named them.
const screen = [el(1, "text field", "Search", { editable: true }), el(2, "button", "Send"), el(3, "text field", "Pass", { editable: true, password: true })];
assert.deepEqual(recordStep(screen, { kind: "type", n: 1, text: "Highlife", direction: "" }, task), { do: "type", role: "text field", label: "Search", slot: 0 });
assert.equal(recordStep(screen, { kind: "type", n: 1, text: "my secret", direction: "" }, task), null);
assert.equal(recordStep(screen, { kind: "type", n: 3, text: "Highlife", direction: "" }, task), null);
// Never a step that can't be undone.
assert.equal(recordStep(screen, { kind: "tap", n: 2, text: "", direction: "" }, task), null);
for (const w of ["Send", "Pay now", "Delete chat", "Transfer money", "Buy", "Remove"]) assert.ok(looksFinal(w), w);
for (const w of ["Reply", "Check-out", "Envoyer", "Payer", "Répondre", "S\u2019abonner", "Enviar", "Cerrar sesión", "Löschen", "Bestätigen", "Tuma", "Lipa sasa"])
  assert.ok(looksFinal(w), w);
for (const w of ["", "Search", "Next", "Sender", "Postcards", "Payton", "Rechercher", "Buscar", "7", "Отмена"]) assert.ok(!looksFinal(w), w);
assert.deepEqual(recordStep([], { kind: "back", n: 0, text: "", direction: "" }, task), { do: "back" });

// A step is found only when exactly one control matches.
const step = { do: "tap", role: "button", label: "Library" };
assert.equal(findTarget([el(7, "button", "library")], step), 7);
assert.equal(findTarget([el(7, "button", "Home")], step), "none");
assert.equal(findTarget([el(7, "button", "Library"), el(8, "button", "Library")], step), "many");
assert.equal(findTarget([el(7, "text", "Library")], step), "none");
assert.equal(findTarget([el(1, "text field", "Search")], { do: "type", role: "text field", label: "Search", slot: 0 }), "none");

assert.equal(worthKeeping([{ do: "back" }]), false);
assert.equal(worthKeeping([{ do: "back" }, { do: "back" }]), true);
assert.equal(routeKey("a.b", "1.2", "play"), "a.b|1.2|play");
console.log("routes: all passed");
