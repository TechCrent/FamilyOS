"use client";

import { useEffect, useId } from "react";
import { ArrowUpDown } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useMembers } from "@/components/ui/PersonPicker";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { COMMON_CHOICES, describeChoice, relationshipChoices, sentenceNames, shortRole, swapChoice } from "@/lib/relationships";

type Props = {
  /** The person the sentence starts with, and the one it ends on: a name, or the id of someone already recorded. */
  subject: { name?: string; id?: string };
  anchor: { name?: string; id?: string };
  types: readonly string[];
  value: string;
  onChange: (choice: string) => void;
  customLabel?: string;
};

const initials = (name: string) => name.split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "?";
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * Recording how two people are related (PH-013): finish the sentence "Esi is Kofi's …" and see the two of them in
 * their places before saving. Nobody is asked "which way".
 */
export function RelationshipField({ subject, anchor, types, value, onChange, customLabel }: Props) {
  const id = useId();
  const { members, ensure } = useMembers();
  useEffect(() => ensure(), [ensure]);
  const nameOf = (who: Props["subject"], fallback: string) => who.name?.trim() || members.find((m) => m.person_id === who.id)?.display_name || fallback;
  const [subjectName, anchorName] = [nameOf(subject, "The new person"), nameOf(anchor, "The other person")];
  const names = sentenceNames(subjectName, anchorName);
  const known = subjectName !== "The new person";
  const starts = known ? names.subject : subjectName;
  const ends = anchorName === "The other person" ? "the other person" : names.anchor;
  const all = relationshipChoices(types);
  const said = describeChoice(value, customLabel);
  const swapped = value ? swapChoice(value) : null;
  const sentence = said ? `${starts} is ${ends}'s ${said.subjectIs}` : "";
  const reverse = said?.anchorIs ? `${capital(ends)} is ${known ? starts : "the new person"}'s ${said.anchorIs}` : "";

  return (
    <div className="relation-field">
      <label className="ui-field" htmlFor={id}>
        {starts} is {ends}&apos;s… (required)
        <SearchSelect id={id} name="relationship" value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">Choose…</option>
          {[...all].sort((a, b) => Number(COMMON_CHOICES.includes(b.id)) - Number(COMMON_CHOICES.includes(a.id))).map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </SearchSelect>
      </label>
      {said ? (
        <div className="relation-preview">
          <div className="relation-stage" data-place={said.place} aria-hidden="true">
            <span className="relation-line" key={said.place === "beside" ? "beside" : value} />
            <Person who="anchor" name={capital(anchorName)} role={said.anchorIs} />
            <Person who="subject" name={subjectName} role={said.subjectIs} />
          </div>
          <p className="relation-said" role="status">
            <strong>{sentence}</strong>
            {reverse && reverse !== sentence ? <span className="muted small">{reverse}</span> : null}
          </p>
          {swapped ? (
            <Button type="button" size="small" variant="secondary" className="relation-swap" data-turned={value.endsWith(":to")} onClick={() => onChange(swapped)}>
              <ArrowUpDown size={15} aria-hidden="true" /> Swap them round
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function Person({ who, name, role }: { who: "subject" | "anchor"; name: string; role: string | null }) {
  return (
    <div className={`relation-person relation-${who}`}>
      <span className="relation-face">{initials(name)}</span>
      <span className="relation-name">{name}</span>
      {role ? <span className="relation-role" key={role}>{capital(shortRole(role))}</span> : null}
    </div>
  );
}
