/**
 * Meetings, elections, offices and family rules: the shapes the API sends and how they are worded on the phone.
 * The server decides who may see and do what; these helpers only word and sort what comes back.
 */

export type Meeting = {
  id: string; body: { id: string; name: string }; title: string; kind: string; starts_at: string; location: string; virtual_link?: string;
  agenda: string[]; status: string; confidential: boolean; minutes: string; minutes_status: string;
  attendance: { person_id: string; person: string; status: string }[]; members: { person_id: string; person: string; role: string }[];
  quorum: { voting_members: number; voting_present: number; needed: number; quorate: boolean };
  can_rsvp: boolean; my_status: string | null;
  proposals?: { id: string; reference: string; title: string; status: string }[];
};
export type Candidate = { id: string; person: string; accepted: boolean | null; statement: string; is_me: boolean };
export type Election = {
  id: string; office: { id: string; title: string; seats: number }; electorate_body: string; status: string; method: string;
  secret_ballot: boolean; closes_at: string | null; candidates: Candidate[]; can_vote: boolean; can_nominate: boolean; i_voted: boolean;
  eligible: number; votes_cast: number; settled: boolean; outcome_disputed: boolean;
  result: { counts?: { candidate: string; votes: number }[]; winners?: string[]; tie?: boolean; note?: string };
};
export type Holder = { id: string; name: string; kind: string; status: string; current: boolean; ends_on: string | null };
export type Office = {
  id: string; title: string; body_id: string | null; description?: string; responsibilities?: string; selection_method: string;
  term_months: number | null; seats: number; holders: Holder[];
};
export type Body = { id: string; name: string };
export type Version = { id: string; number: number; text: string; change_summary: string; effective_from: string | null };
export type Instrument = { id: string; kind: string; title: string; status: string; current_version: Version | null; versions?: Version[] };

/** What is still ahead, soonest first, and what has gone by, latest first. A cancelled meeting is past. */
export function splitMeetings(rows: Meeting[], now: number = Date.now()): { coming: Meeting[]; past: Meeting[] } {
  const live = (m: Meeting) => m.status === "scheduled" && Date.parse(m.starts_at) > now;
  const at = (m: Meeting) => Date.parse(m.starts_at) || 0;
  return {
    coming: rows.filter(live).sort((a, b) => at(a) - at(b)),
    past: rows.filter((m) => !live(m)).sort((a, b) => at(b) - at(a)),
  };
}

/** Their answer to "will you come", in a few words; empty when they haven't answered. */
export function answerWords(status: string | null | undefined): string {
  if (status === "coming") return "You're coming";
  if (status === "present" || status === "remote") return "You were there";
  if (status === "apologies") return "You can't come";
  return "";
}

const STAGE: Record<string, string> = {
  nominations: "Taking nominations", voting: "Voting", closed: "Counting", certified: "Done", cancelled: "Cancelled",
};
export const stageWords = (status: string) => STAGE[status] || status;

/** Elections still going come first; finished ones after. */
export function sortElections(rows: Election[]): Election[] {
  const rank = (e: Election) => (e.status === "voting" ? 0 : e.status === "nominations" ? 1 : e.status === "closed" ? 2 : 3);
  return [...rows].sort((a, b) => rank(a) - rank(b));
}

/** What a nominated person may still do: answer once, while nominations are open. */
export function myNomination(e: Election): Candidate | null {
  const mine = e.candidates.find((c) => c.is_me);
  return mine && e.status === "nominations" ? mine : null;
}

/** Candidates who can be voted for: not those who declined. */
export function ballotCandidates(e: Election): Candidate[] {
  return e.candidates.filter((c) => c.accepted !== false);
}

/** The winners' names once an election is done; empty while it isn't, or on a tie. */
export function winnersOf(e: Election): string[] {
  return e.status === "certified" && !e.result.tie ? e.result.winners || [] : [];
}

/** Offices with someone in them first, sorted by title. */
export function holdersLine(o: Office): string {
  const now = o.holders.filter((h) => h.current).map((h) => h.name);
  return now.length ? now.join(", ") : "Nobody holds it now";
}

/** A rule's date in force or its version, for its line. */
export function versionLine(i: Instrument): string {
  const v = i.current_version;
  return v ? `Version ${v.number}` : "No version in force";
}

/** Keep only rules that have text to read. */
export const readable = (rows: Instrument[]) => rows.filter((i) => i.current_version && i.current_version.text.trim());
