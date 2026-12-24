import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { choiceType, COMMON_CHOICES, describeChoice, midSentence, relationshipChoices, relationshipEnds, sentenceNames, shortRole, siblingNote, swapChoice } from "./relationships.ts";

const TYPES = ["biological_parent", "adoptive_parent", "step_parent", "guardian", "legal_dependant", "spouse", "former_spouse", "partner", "former_partner", "sibling", "maternal_half_sibling", "paternal_half_sibling", "half_sibling", "adoptive_sibling", "step_sibling", "extended", "custom"];
const ids = relationshipChoices(TYPES).map((c) => c.id);

// "Esi is Kofi's parent" stores Esi as the parent: the mistake behind PH-013.
assert.deepEqual(relationshipEnds("biological_parent:from", "esi", "kofi"), { from_person_id: "esi", to_person_id: "kofi" });
assert.deepEqual(describeChoice("biological_parent:from"), { subjectIs: "parent", anchorIs: "child", place: "above" });
// "Ama is Kofi's child" stores Kofi as the parent.
assert.deepEqual(relationshipEnds("biological_parent:to", "ama", "kofi"), { from_person_id: "kofi", to_person_id: "ama" });
assert.deepEqual(describeChoice("biological_parent:to"), { subjectIs: "child", anchorIs: "parent", place: "below" });
// The server's "legal dependant" is what `from` is.
assert.deepEqual(describeChoice("legal_dependant:from"), { subjectIs: "legal dependant", anchorIs: "responsible adult", place: "below" });
assert.equal(describeChoice("legal_dependant:to").place, "above");

assert.equal(new Set(ids).size, ids.length, "no choice twice");
assert.deepEqual([...new Set(ids.map(choiceType))].sort(), [...TYPES].sort(), "every server type can be chosen");
assert.ok(COMMON_CHOICES.every((id) => ids.includes(id)));
assert.equal(ids.filter((id) => id.startsWith("sibling:")).length, 1, "a two-way relationship is offered once");
assert.ok(relationshipChoices(["godparent"]).some((c) => c.label === "Godparent"));

// Swapping twice comes back, and always trades the two sides.
for (const id of ids) {
  const other = swapChoice(id);
  if (!other) continue;
  assert.equal(swapChoice(other), id);
  assert.equal(describeChoice(other).subjectIs, describeChoice(id).anchorIs);
}
assert.equal(swapChoice("spouse:from"), null);
// Siblings of every kind read the same from either side, and half-siblings say which parent.
for (const t of ["sibling", "maternal_half_sibling", "paternal_half_sibling", "half_sibling", "adoptive_sibling", "step_sibling"]) {
  const said = describeChoice(`${t}:from`);
  assert.equal(said.subjectIs, said.anchorIs);
  assert.equal(swapChoice(`${t}:from`), null);
}
assert.equal(describeChoice("maternal_half_sibling:from").subjectIs, "half-sibling, same mother");
assert.equal(shortRole("half-sibling, same mother"), "half-sibling");
assert.equal(siblingNote("sibling"), "");
assert.equal(siblingNote("paternal_half_sibling"), "Half-sibling, same father");
assert.equal(describeChoice(""), null);
assert.equal(describeChoice("custom:from", " "), null);
assert.equal(describeChoice("custom:from", "godmother").subjectIs, "godmother");

assert.deepEqual(sentenceNames("Esi Appiah", "Kofi Appiah"), { subject: "Esi", anchor: "Kofi" });
assert.deepEqual(sentenceNames("Kofi Mensah", "Kofi Appiah"), { subject: "Kofi Mensah", anchor: "Kofi Appiah" });
assert.deepEqual(sentenceNames("The new person", "Kofi Appiah"), { subject: "The new person", anchor: "Kofi" });
assert.equal(midSentence("The new person"), "the new person");
assert.equal(midSentence("Thea"), "Thea");

// The console's copy must stay the same.
const body = (path) => readFileSync(new URL(path, import.meta.url), "utf8").replace(/\r\n/g, "\n").split("*/\n").slice(1).join("*/\n");
assert.equal(body("../../console/src/lib/relationships.ts"), body("./relationships.ts"), "the two copies differ");
console.log("relationships ok");
