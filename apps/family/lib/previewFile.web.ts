/** Reading a chosen file in a browser. PDFs open in a tab of their own: the browser has its own reader. */
const MAX_TEXT_BYTES = 400 * 1024;
const MAX_TEXT_SHOWN = 60_000;

export type PdfPages = { count: number; page: (index: number, width: number) => Promise<{ uri: string; ratio: number }>; close: () => void };

export async function openPdf(_uri: string): Promise<PdfPages | null> {
  return null;
}

export async function clearPreviews(): Promise<void> {}

/** The page's own hold on a file, for as long as its preview is open (lib/fileSave.web.ts lets go after a minute). */
export async function holdFile(uri: string): Promise<{ uri: string; letGo: () => void }> {
  const held = URL.createObjectURL(await (await fetch(uri)).blob());
  return { uri: held, letGo: () => URL.revokeObjectURL(held) };
}

export async function readText(uri: string): Promise<string | null> {
  const file = await (await fetch(uri)).blob();
  return file.size > MAX_TEXT_BYTES ? null : (await file.text()).slice(0, MAX_TEXT_SHOWN);
}
