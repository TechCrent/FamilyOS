/** A place on OpenStreetMap, which needs no key or account. */
export function directionsTo(place: string): string {
  return `https://www.openstreetmap.org/search?query=${encodeURIComponent(place.trim())}`;
}
