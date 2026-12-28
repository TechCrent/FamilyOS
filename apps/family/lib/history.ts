/** Family stories and the archive: the shapes the API sends and how they are worded on the phone. */
import type { RecordPhoto } from "./recordPhotos";

export type Story = {
  id: string; title: string; text: string; source: string; narrator: string; person: string | null; life_event: string | null;
  contributor: string | null; at: string; can_edit: boolean; photos: RecordPhoto[]; notes: { kind: string; text: string; author: string | null; at: string }[];
};
export type ArchiveItem = {
  id: string; category: string; title: string; description: string; tags: string[]; date: string | null; date_precision: string; date_text: string;
  collection: string | null; people: { id: string; name: string }[]; contributor: string | null; source: string; physical_location: string;
  digitisation_status: string; restricted: boolean; pending_restriction: boolean; can_edit: boolean; has_file: boolean;
  file_available?: boolean; document_id?: string | null; transcript?: string; photos: RecordPhoto[];
};
export type ArchiveOverview = {
  archive_categories: string[]; digitisation: string[]; collections: { id: string; name: string; restricted: boolean }[];
};

/** When an archive item is from, in few words: the year when only that is certain, else what was written. */
export function itemWhen(i: Pick<ArchiveItem, "date" | "date_precision" | "date_text">): string {
  if (!i.date) return i.date_text || "Undated";
  const year = i.date.slice(0, 4);
  if (i.date_precision === "exact") return i.date;
  if (i.date_precision === "month") return i.date.slice(0, 7);
  if (i.date_precision === "estimated") return `About ${year}`;
  return year;
}

/** The line under an item's title: kind, when, who is in it. */
export function itemLine(i: ArchiveItem, kind: string): string {
  return [kind, itemWhen(i), i.people.length ? i.people.map((p) => p.name).join(", ") : null].filter(Boolean).join(" · ");
}

/** Whether a picture can be shown: a photograph whose file this person may open. */
export function pictureOf(i: Pick<ArchiveItem, "category" | "file_available" | "document_id">): string | null {
  return i.category === "photograph" && i.file_available && i.document_id ? i.document_id : null;
}

/** The small picture for an item in a list: its linked photograph, else its first added photo. */
export function thumbOf(i: Pick<ArchiveItem, "id" | "category" | "file_available" | "document_id" | "photos">): string | null {
  const doc = pictureOf(i);
  if (doc) return `/documents/${doc}/preview/`;
  return i.photos?.length ? `/families/archive/${i.id}/photos/${i.photos[0].id}/` : null;
}

/** The first words of a story, for its row. */
export function storyPreview(text: string, max = 90): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length <= max ? flat : `${flat.slice(0, max).replace(/\s+\S*$/, "")}…`;
}

/** Who a story is about: a person or an event. */
export const storyAbout = (s: Pick<Story, "person" | "life_event">) => s.person || s.life_event || "";

/** A reason for asking to restrict must be at least this long, as the server wants. */
export const RESTRICT_MIN = 10;
export const restrictProblem = (reason: string) => (reason.trim().length < RESTRICT_MIN ? "Say a little more, at least 10 letters." : null);
