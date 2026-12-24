/**
 * Recording how two people are related, in plain words (PH-013). Nobody picks a direction: they finish the sentence
 * "Esi is Kofi's …", and the choice carries which way round the server stores it.
 *
 * The server stores "from is to's <type>". A choice's id is "<type>:from" when the person the sentence starts with
 * (the subject) is `from`, or "<type>:to" when they are `to`. The family app has the same file.
 */
export type Place = "above" | "below" | "beside";
export type RelationshipChoice = { id: string; label: string };

type Words = { from: string; to: string; place: Place };

/** What `from` is to `to`, what `to` is to `from`, and where `from` stands beside `to` in the family. */
const WORDS: Record<string, Words> = {
  biological_parent: { from: "parent", to: "child", place: "above" },
  spouse: { from: "husband or wife", to: "husband or wife", place: "beside" },
  sibling: { from: "sibling", to: "sibling", place: "beside" },
  adoptive_parent: { from: "adoptive parent", to: "adopted child", place: "above" },
  step_parent: { from: "step-parent", to: "step-child", place: "above" },
  maternal_half_sibling: { from: "half-sibling, same mother", to: "half-sibling, same mother", place: "beside" },
  paternal_half_sibling: { from: "half-sibling, same father", to: "half-sibling, same father", place: "beside" },
  half_sibling: { from: "half-sibling", to: "half-sibling", place: "beside" },
  adoptive_sibling: { from: "adoptive sibling", to: "adoptive sibling", place: "beside" },
  step_sibling: { from: "step-sibling", to: "step-sibling", place: "beside" },
  guardian: { from: "guardian", to: "ward", place: "above" },
  legal_dependant: { from: "legal dependant", to: "responsible adult", place: "below" },
  former_spouse: { from: "former husband or wife", to: "former husband or wife", place: "beside" },
  partner: { from: "partner", to: "partner", place: "beside" },
  former_partner: { from: "former partner", to: "former partner", place: "beside" },
  extended: { from: "relative", to: "relative", place: "beside" },
};

/** The everyday ones, offered first. */
export const COMMON_CHOICES = ["biological_parent:from", "biological_parent:to", "spouse:from", "partner:from", "sibling:from"];

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** Every way to finish the sentence, from the types the server offers. A two-sided type appears once per side. */
export function relationshipChoices(types: readonly string[]): RelationshipChoice[] {
  const known = Object.keys(WORDS).filter((t) => types.includes(t)).flatMap((t) => {
    const w = WORDS[t];
    const one = { id: `${t}:from`, label: t === "half_sibling" ? "Half-sibling, not sure which parent" : capital(w.from) };
    return w.from === w.to ? [one] : [one, { id: `${t}:to`, label: capital(w.to) }];
  });
  // A type added on the server later still shows, under its own name.
  const unknown = types.filter((t) => t !== "custom" && !(t in WORDS)).map((t) => ({ id: `${t}:from`, label: capital(t.replace(/_/g, " ")) }));
  return [...known, ...unknown, ...(types.includes("custom") ? [{ id: "custom:from", label: "Something else" }] : [])];
}

function parts(id: string) {
  const [type, side] = id.split(":");
  return { type, subjectIsFrom: side !== "to" };
}

export function choiceType(id: string): string {
  return parts(id).type;
}

const FLIP: Record<Place, Place> = { above: "below", below: "above", beside: "beside" };

export type Described = {
  /** What the subject is to the anchor, e.g. "parent". */
  subjectIs: string;
  /** What the anchor is to the subject, e.g. "child"; null for a relationship they named themselves. */
  anchorIs: string | null;
  /** Where the subject stands beside the anchor. */
  place: Place;
};

export function describeChoice(id: string, customLabel = ""): Described | null {
  if (!id) return null;
  const { type, subjectIsFrom } = parts(id);
  if (type === "custom") return customLabel.trim() ? { subjectIs: customLabel.trim(), anchorIs: null, place: "beside" } : null;
  const w = WORDS[type];
  if (!w) return { subjectIs: type.replace(/_/g, " "), anchorIs: null, place: "beside" };
  return subjectIsFrom
    ? { subjectIs: w.from, anchorIs: w.to, place: w.place }
    : { subjectIs: w.to, anchorIs: w.from, place: FLIP[w.place] };
}

/** A relationship short enough to go under a face: "half-sibling, same mother" becomes "half-sibling". */
export function shortRole(role: string): string {
  return role.split(",")[0];
}

/** How two siblings are, for under a sibling's card in the tree; nothing for full siblings. */
export function siblingNote(type: string | undefined): string {
  const w = type && type !== "sibling" ? WORDS[type] : undefined;
  return w ? capital(w.from) : "";
}

/** The same relationship the other way round, or null when both ways mean the same. */
export function swapChoice(id: string): string | null {
  const { type, subjectIsFrom } = parts(id);
  const w = WORDS[type];
  return w && w.from !== w.to ? `${type}:${subjectIsFrom ? "to" : "from"}` : null;
}

/** Who the server stores as `from` and as `to`. */
export function relationshipEnds(id: string, subjectId: string, anchorId: string): { from_person_id: string; to_person_id: string } {
  return parts(id).subjectIsFrom
    ? { from_person_id: subjectId, to_person_id: anchorId }
    : { from_person_id: anchorId, to_person_id: subjectId };
}

/** A name inside a sentence: "The new person" becomes "the new person". */
export function midSentence(name: string): string {
  return name.startsWith("The ") ? `the ${name.slice(4)}` : name;
}

/** First names for the sentences; full names when the two share a first name. "The new person" (no name yet) stays whole. */
export function sentenceNames(subject: string, anchor: string): { subject: string; anchor: string } {
  const short = (name: string) => (name.startsWith("The ") ? name : name.trim().split(/\s+/)[0]);
  const [a, b] = [short(subject), short(anchor)];
  return a.toLowerCase() === b.toLowerCase() ? { subject: subject.trim(), anchor: anchor.trim() } : { subject: a, anchor: b };
}
