/** Books that businesses and properties use: how one is named when several share it, and what the console may do in it. */
export function usedByLine(n: number | null | undefined): string {
  return n && n > 0 ? `Also used by ${n} ${n === 1 ? "place" : "places"}` : "";
}
export function bookOptionLabel(b: { name: string; currency: string; used_by_places?: number | null }): string {
  return [`${b.name} (${b.currency})`, usedByLine(b.used_by_places)].filter(Boolean).join(" \u00b7 ");
}

/** A book made for a business or a property: the console records in it but never approves, keeps an account or sets it up. */
export function isPlaceBook(e: { entity_type: string; group?: string | null }): boolean {
  return e.group === "businesses" || e.group === "properties" || (!e.group && (e.entity_type === "business" || e.entity_type === "property"));
}
export function placeBookView<T extends { entity_type: string; group?: string | null; access: { approve: boolean; keeper?: boolean } }>(e: T): T {
  return isPlaceBook(e) ? { ...e, access: { ...e.access, approve: false, keeper: false } } : e;
}
