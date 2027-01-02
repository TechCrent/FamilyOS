/** Giving someone access to a property, or to one part of it: the choices, in plain words. The server checks again. */
export type AccessForm = { who: string; part: string; rights: string[]; purpose: string; until: string };

const RIGHTS = [
  { id: "view", label: "See it", part: true },
  { id: "maintenance", label: "Look after repairs", part: true },
  { id: "tenants", label: "Look after tenants and who lives there", part: true },
  { id: "inspections", label: "Do inspections", part: true },
  { id: "edit", label: "Change its details", part: true },
  { id: "documents", label: "Manage its documents", part: false },
  { id: "finance", label: "Confirm its rent and money", part: false },
];

/** Money and papers belong to the whole property, so they can't be given for one part. */
export const rightsFor = (part: string) => RIGHTS.filter((r) => !part || r.part);

export function accessProblem(f: AccessForm): string | null {
  if (!f.who) return "Choose who.";
  if (!f.rights.length) return "Choose what they can do.";
  return f.purpose.trim() ? null : "Say what it is for.";
}

export function accessPayload(f: AccessForm) {
  const allowed = new Set(rightsFor(f.part).map((r) => r.id));
  return {
    username: f.who, purpose: f.purpose.trim(), actions: [...new Set(["view", ...f.rights])].filter((r) => allowed.has(r)),
    component_ids: f.part ? [f.part] : [], expires_on: f.until || null,
  };
}

export function accessWords(g: { actions: string[]; component_ids?: string[]; expires_on: string | null }, parts: { value: string; label: string }[]): string {
  const what = RIGHTS.filter((r) => g.actions.includes(r.id) && (r.id !== "view" || g.actions.length === 1)).map((r) => r.label);
  const where = g.component_ids?.length ? `Only ${g.component_ids.map((id) => parts.find((p) => p.value === id)?.label || "a closed part").join(", ")}` : null;
  return [where, what.join(", "), g.expires_on ? `Until ${g.expires_on.split("-").reverse().join("/")}` : null].filter(Boolean).join(" · ");
}
