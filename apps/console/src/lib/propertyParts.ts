/** The parts of a property (buildings, floors, rooms): shapes and small rules. The server decides what is allowed and checks again. */

export type Part = { id: string; name: string; component_type: string; type_label?: string; parent?: string | null; reference?: string; description?: string; inside?: number };
export type PartLevel = {
  here: Part | null;
  path: { id: string; name: string }[];
  parts: Part[];
  types: { value: string; label: string }[];
  can: { add: boolean; edit: boolean; move: boolean; close: boolean };
};

/** Bigger things hold smaller ones, as on the server. */
const LAYERS: Record<string, number> = { portfolio: 0, parcel: 1, building: 2, house: 2, floor: 3, unit: 4, room: 5, facility: 5, store: 5 };
const layer = (type: string) => LAYERS[type] ?? 0;

export const MOST_AT_ONCE = 60;

/** The kind most likely wanted here: rooms on a floor, floors in a building, buildings on the property. */
export function likelyType(level: Pick<PartLevel, "here" | "types">): string {
  const wanted = !level.here ? "building" : level.here.component_type === "building" ? "floor" : "room";
  return level.types.some((t) => t.value === wanted) ? wanted : level.types[0]?.value || "";
}

export type AddForm = { type: string; many: boolean; name: string; count: string; first: string };

const whole = (v: string) => (/^\d+$/.test(v.trim()) ? Number(v.trim()) : null);

export function addProblem(f: AddForm): string | null {
  if (!f.type) return "Choose what it is.";
  if (!f.many) return f.name.trim() ? null : "Name it.";
  const count = whole(f.count);
  if (count === null || count < 1 || count > MOST_AT_ONCE) return `Add between 1 and ${MOST_AT_ONCE} at a time.`;
  return whole(f.first) === null ? "Write the first number, such as 101." : null;
}

export function addPayload(f: AddForm, parentId: string | null) {
  const base = { component_type: f.type, parent_id: parentId };
  return f.many ? { ...base, count: Number(f.count), first: Number(f.first), name: f.name.trim() } : { ...base, name: f.name.trim() };
}

/** "Room 101 to Room 120", so it is clear what will be made. */
export function addPreview(f: AddForm, label: string): string | null {
  if (!f.many || addProblem(f)) return null;
  const word = f.name.trim() || label;
  const first = Number(f.first);
  const last = first + Number(f.count) - 1;
  return first === last ? `Adds ${word} ${first}.` : `Adds ${word} ${first} to ${word} ${last}.`;
}

/** Where a part can move to: anything bigger than it that isn't inside it, named with the way to it. */
export function moveTargets(all: Part[], moving: Part): { id: string; label: string }[] {
  const byId = new Map(all.map((p) => [p.id, p]));
  const way = (p: Part): Part[] => {
    const out: Part[] = [];
    for (let at: Part | undefined = p; at && !out.includes(at); at = at.parent ? byId.get(at.parent) : undefined) out.unshift(at);
    return out;
  };
  const now = byId.get(moving.id)?.parent ?? moving.parent ?? null;
  return all
    .filter((p) => layer(p.component_type) < layer(moving.component_type) && p.id !== now && !way(p).some((x) => x.id === moving.id))
    .map((p) => ({ id: p.id, label: way(p).map((x) => x.name).join(", ") }))
    .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
}

/** Every part with the way to it, for a "where" list: "Main building, First floor, Room 101". */
export function partNames(all: Part[]): { value: string; label: string }[] {
  const byId = new Map(all.map((p) => [p.id, p]));
  const way = (p: Part, depth = 0): string => {
    const up = p.parent && depth < 12 ? byId.get(p.parent) : undefined;
    return up ? `${way(up, depth + 1)}, ${p.name}` : p.name;
  };
  return all.map((p) => ({ value: p.id, label: way(p) })).sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
}

const ROOMS = new Set(["room", "unit", "facility", "store", "house"]);

/** The rooms inside a part (itself too, if it is one), or every room of the property. */
export function roomsUnder(all: Part[], under: string | null): { value: string; label: string }[] {
  const byId = new Map(all.map((p) => [p.id, p]));
  const inside = (p: Part): boolean => {
    let at: Part | undefined = p;
    for (let i = 0; at && i < 12; i++) {
      if (at.id === under) return true;
      at = at.parent ? byId.get(at.parent) : undefined;
    }
    return !under;
  };
  const rooms = new Set(all.filter((p) => ROOMS.has(p.component_type) && inside(p)).map((p) => p.id));
  return partNames(all).filter((p) => rooms.has(p.value));
}
