/** Only ordinary web pages open from an answer: the server checked them, and this checks again (stage 10). */
export function webAddress(url: string | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return (u.protocol === "https:" || u.protocol === "http:") && !u.username && !u.password ? url : null;
  } catch {
    return null;
  }
}
