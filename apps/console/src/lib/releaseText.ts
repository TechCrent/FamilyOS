/** The words of a release, read from a .txt file. */
export const NOTES_LIMIT = 3000;
const MAX_BYTES = 64_000;

/** The file's words, or a plain reason it can't be used. Notepad saves as UTF-8 or UTF-16, so both are read. */
export function readReleaseText(name: string, bytes: Uint8Array): { text: string } | { error: string } {
  if (!name.toLowerCase().endsWith(".txt")) return { error: "Choose a .txt file." };
  const tooLong = { error: `That text is too long. It can have up to ${NOTES_LIMIT.toLocaleString("en-GB")} characters.` };
  if (bytes.length > MAX_BYTES) return tooLong;
  const encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le" : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "utf-8";
  let text: string;
  try {
    text = new TextDecoder(encoding, { fatal: true }).decode(bytes).replace(/\r\n?/g, "\n").trim();
  } catch {
    return { error: "That file couldn't be read as text. Save it again as UTF-8." };
  }
  if (!text) return { error: "That file is empty." };
  if (text.includes("\u0000")) return { error: "That file couldn't be read as text. Save it again as UTF-8." };
  return text.length > NOTES_LIMIT ? tooLong : { text };
}
