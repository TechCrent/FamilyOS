import assert from "node:assert/strict";
import { kindRows, activeNote, lateNote, nextLine, pieces, returnPieces, returnsFrom } from "../src/lib/investmentSummary.ts";

const rows = [
  { currency: "GHS", invested: "5000.00", worth: "5400.00", money_in: "5000.00", money_back: "300.00", gained: "250.00", unrealised: "100.00" },
  { currency: "USD", invested: "100.00", worth: "90.00", money_in: "100.00", money_back: "0.00", gained: "-12.50", unrealised: "-10.00" },
  { currency: "EUR", invested: "0.00", worth: "0.00", money_in: "0.00", money_back: "0.00", gained: "0.00", unrealised: "0.00" },
];

// Each currency on its own, empty ones left out.
assert.deepEqual(pieces(rows, "invested", true).map((p) => p.text), ["GHS 5,000.00", "USD 100.00"]);
assert.deepEqual(pieces(rows, "money_back", true).map((p) => p.text), ["GHS 300.00"]);
assert.deepEqual(pieces(rows, "gained", true, true), [{ text: "+GHS 250.00", tone: "money-in" }, { text: "−USD 12.50", tone: "money-out" }]);
// Hidden: stars, no sign, no colour, so a loss cannot be told from a gain.
assert.deepEqual(pieces(rows, "gained", false, true), [{ text: "GHS *****", tone: "" }, { text: "USD *****", tone: "" }]);
assert.deepEqual(pieces(rows, "worth", false), [{ text: "GHS *****", tone: "" }, { text: "USD *****", tone: "" }]);
assert.deepEqual(pieces([], "invested", true), []);
// A plain figure (not a gain) is never coloured or signed.
assert.deepEqual(pieces(rows, "gained", true, false).map((p) => p.tone), ["", ""]);

assert.deepEqual(returnPieces([{ currency: "GHS", value: "7.20" }, { currency: "USD", value: null }], true), [{ text: "GHS 7.20%", tone: "" }]);
assert.deepEqual(returnPieces([{ currency: "GHS", value: "-2.00" }], false), [{ text: "GHS *****", tone: "" }]);

assert.equal(activeNote({ count: 3, closed_count: 0, hidden_count: 0 }), "In 3 active investments");
assert.equal(activeNote({ count: 1, closed_count: 2, hidden_count: 1 }), "In 1 active investment · 2 closed · 1 you cannot see");
assert.equal(activeNote({ count: 0, closed_count: 0, hidden_count: 0 }), "Nothing invested right now");
assert.equal(lateNote(0), null);
assert.equal(lateNote(1), "1 is late");
assert.equal(lateNote(2), "2 are late");

const next = { investment_id: "i", name: "T-bill 91", date: "2027-03-12", what: "maturity", amount: "5200.00", currency: "GHS" };
const words = { maturity: "Matures" };
const day = (iso) => iso;
assert.equal(nextLine(null, words, day, true), null);
assert.deepEqual(nextLine(next, words, day, true), { title: "Matures 2027-03-12", note: "T-bill 91 · about GHS 5,200.00" });
assert.deepEqual(nextLine(next, words, day, false), { title: "Matures 2027-03-12", note: "T-bill 91 · about GHS *****" });
assert.equal(nextLine({ ...next, amount: null }, words, day, true).note, "T-bill 91");

assert.deepEqual(returnsFrom(null), []);
assert.deepEqual(returnsFrom({ currencies: ["GHS"], performance: { return_per_year: "7" } }), [{ currency: "GHS", value: "7" }]);
assert.deepEqual(returnsFrom({ currencies: ["GHS", "USD"], performance: { return_per_year: "7" }, by_currency: { GHS: { performance: { return_per_year: "7" } }, USD: { performance: { return_per_year: null } } } }), [{ currency: "GHS", value: "7" }, { currency: "USD", value: null }]);
assert.deepEqual(returnsFrom({ currencies: ["GHS", "USD"], performance: { return_per_year: "7" } }), []);
console.log("investment summary ok");

// The split by kind hides its amounts and its shares, and never compares two currencies.
{
  const kinds = [{ kind: "tb", label: "Treasury bill", count: 2, currencies: [{ currency: "GHS", held: "6000.00" }] }, { kind: "fd", label: "Fixed deposit", count: 1, currencies: [{ currency: "GHS", held: "2000.00" }] }];
  assert.deepEqual(kindRows(kinds, true).map((k) => [k.label, k.share]), [["Treasury bill (2)", 6000], ["Fixed deposit", 2000]]);
  const hidden = kindRows(kinds, false);
  assert.ok(hidden.every((k) => k.share === null && !/\d/.test(k.amounts)));
  const mixed = [kinds[0], { ...kinds[1], currencies: [{ currency: "USD", held: "10.00" }] }];
  assert.ok(kindRows(mixed, true).every((k) => k.share === null));
}
