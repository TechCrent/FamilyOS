/** Errors as people should read them. A native part's own wording ("Call to function … has been rejected") never shows. */

const TECHNICAL = /call to function|calling the '|function has failed|caused by:|\bERR_[A-Z_]+\b|java\.|android\.|kotlin\.|undefined is not|cannot read propert|null reference|is not a function|JSON Parse|unexpected token/i;

export function isTechnical(text: string): boolean {
  return TECHNICAL.test(text);
}

export function plainError(error: unknown, fallback = "Something went wrong. Try again."): string {
  const text = error instanceof Error ? error.message.trim() : "";
  return !text || isTechnical(text) ? fallback : text;
}
