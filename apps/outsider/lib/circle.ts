/** What Family Circle knows about the signed-in person. */

export type MyProfile = {
  username: string;
  name: string;
  legal_name: string;
  phone: string;
  email: string;
  has_photo: boolean;
  photo_version: string;
  /** Messages are on for them (circle plan §6a). */
  messages: boolean;
  since: string | null;
};

/** Where the photo is on the server (never served publicly); loaded through a short-lived link. */
export function photoPath(profile: MyProfile | null | undefined) {
  return profile?.has_photo ? `/circle/me/photo/?v=${profile.photo_version}` : null;
}

export function initialsOf(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase() || "").join("");
}

/** A first name for greetings. */
export function firstName(name: string) {
  return name.split(/\s+/)[0] || name;
}

/** Two-letter initials for an avatar. */
export function initials(name: string) {
  return name.split(/\s+/).filter((w) => /^[A-Za-z]/.test(w)).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}
