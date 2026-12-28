/** D02 family directory and profiles: the shapes the API sends. The server decides what each person may see. */

export type Member = {
  membership_id: string;
  person_id: string;
  public_id: string;
  display_name: string;
  status: string;
  branch: string | null;
  family_role: string;
  is_deceased: boolean;
  has_photo?: boolean;
  has_account: boolean;
  generation: number | null;
  occupation: string;
  location: string;
  pending_mine: boolean;
  /** Added by one person and not yet confirmed by another: the green dot. */
  unconfirmed?: boolean;
};

export type Rel = {
  id: string;
  from_person_id: string;
  from_person_name: string;
  to_person_id: string;
  to_person_name: string;
  relationship_type: string;
  custom_label: string;
  verification_status: string;
  is_disputed: boolean;
  recorded_by?: string | null;
  sensitive?: boolean;
};

export type LifeEvent = {
  id: string;
  event_type: string;
  custom_label: string;
  title: string;
  description: string;
  occurred_on: string | null;
  location: string;
  verification_status: string;
};

export type Profile = {
  id: string;
  public_id: string;
  legal_name: string;
  preferred_name: string;
  has_photo?: boolean;
  display_name: string;
  is_deceased: boolean;
  date_of_death: string | null;
  has_account: boolean;
  is_me: boolean;
  hidden: string[];
  date_of_birth: string | null;
  gender: string | null;
  place_of_birth: string | null;
  nationality: string | null;
  occupation: string | null;
  residence_town: string | null;
  biography: string | null;
  membership: { id: string; status: string; branch: string | null; family_role: string; joined_on: string | null;
    needs_confirmation?: boolean; added_by?: string | null; can_confirm?: boolean } | null;
  name_variations: { name: string; name_type: string }[];
  life_events: LifeEvent[];
  relationships: Rel[];
  /** Parents, husband or wife, siblings and children in words, including what follows from other records. */
  close_family?: CloseRelative[];
};

export type CloseRelative = { person_id: string; name: string; group: string; is: string; detail: string; relationship_id: string | null };

export type FamilyOverview = {
  family: { id: string; name: string; description: string; submission_policy: string };
  me: { person_id: string; username: string };
  can: { manage: boolean; verify: boolean; curate: boolean };
  branches: { id: string; name: string; members: number }[];
  relationship_types: string[];
  to_confirm?: { membership_id: string; person_id: string; name: string; added_by: string; is_deceased: boolean; can_confirm: boolean }[];
  my_submissions: { membership_id: string; name: string; status: string; review_note: string }[];
};

export const PRECISION = ["exact", "month", "year", "estimated", "unknown"] as const;

/** Two-letter initials for an avatar. */
export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter((w) => /^[A-Za-z]/.test(w))
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");
}

/** How the other person in a relationship relates to `me`, e.g. "Mother" or "Spouse". */
export function otherSide(r: Rel, personId: string) {
  const mine = r.from_person_id === personId;
  return { id: mine ? r.to_person_id : r.from_person_id, name: mine ? r.to_person_name : r.from_person_name, outgoing: mine };
}
