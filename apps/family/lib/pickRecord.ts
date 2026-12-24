/** One record out of a loaded list: still loading, found, or missing (the list came back without it, e.g. no access). */
export type Picked<T> = { state: "loading" } | { state: "found"; record: T } | { state: "missing" };

export function pickRecord<T extends { id: string }>(list: T[] | null | undefined, id: string): Picked<T> {
  if (!list) return { state: "loading" };
  const record = list.find((item) => item.id === id);
  return record ? { state: "found", record } : { state: "missing" };
}
