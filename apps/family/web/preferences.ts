/**
 * Takes the place of expo-secure-store in a browser (metro.config.js), which has no secure storage. Only settings that
 * give nothing away are kept: the colours chosen, hidden calendars, and whether the tour was offered. Anything else is
 * dropped. Names are hashed, so a shared computer doesn't show who used it.
 */
const KEPT = /theme|calendar|tour/i;

async function hashed(key: string): Promise<string | null> {
  if (!KEPT.test(key) || /vault/i.test(key)) return null;
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key));
  return `fos.${Array.from(new Uint8Array(digest).slice(0, 12), (b) => b.toString(16).padStart(2, "0")).join("")}`;
}

export async function getItemAsync(key: string): Promise<string | null> {
  const name = await hashed(key);
  return name ? localStorage.getItem(name) : null;
}

export async function setItemAsync(key: string, value: string): Promise<void> {
  const name = await hashed(key);
  if (name) localStorage.setItem(name, value);
}

export async function deleteItemAsync(key: string): Promise<void> {
  const name = await hashed(key);
  if (name) localStorage.removeItem(name);
}
