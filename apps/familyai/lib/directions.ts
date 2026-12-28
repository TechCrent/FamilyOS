/** The way to a place, in whichever map app this phone uses. */
export function directionsTo(place: string): string {
  return `geo:0,0?q=${encodeURIComponent(place.trim())}`;
}
