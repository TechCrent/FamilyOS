/** Errors as people should read them. The server's own friendly messages pass through; a browser's or a script's never do. */

export const OFFLINE_TEXT = "Could not reach the server. Check your connection and try again.";
export const GENERIC_TEXT = "Something went wrong. Try again.";

const NETWORK = /failed to fetch|networkerror|network request failed|load failed|fetch failed|err_internet|err_network|err_connection|err_name_not_resolved/i;
const TECHNICAL = /is not a function|is not defined|is not iterable|is not an object|undefined is not|cannot read propert|cannot set propert|null reference|unexpected token|unexpected end of|json parse|in json at position|not valid json|syntaxerror|typeerror|referenceerror|rangeerror|\bERR_[A-Z_]+\b|call to function|caused by:|java\.|android\./i;

export function isNetworkText(text: string): boolean {
  return NETWORK.test(text);
}

export function isTechnical(text: string): boolean {
  return NETWORK.test(text) || TECHNICAL.test(text);
}

/** The words to show for a failure. A dropped connection gets its own sentence; other technical text gets `fallback`. */
export function plainError(error: unknown, fallback = GENERIC_TEXT): string {
  const text = error instanceof Error ? error.message.trim() : typeof error === "string" ? error.trim() : "";
  if (!text) return fallback;
  if (NETWORK.test(text)) return OFFLINE_TEXT;
  return TECHNICAL.test(text) ? fallback : text;
}
