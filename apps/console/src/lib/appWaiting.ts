/** A new version that has one kind of file and is waiting for the other, in plain words. */
type Waiting = { waiting: Record<"arm64-v8a" | "armeabi-v7a", { version: string } | null> };
const KINDS: { abi: "arm64-v8a" | "armeabi-v7a"; label: string }[] = [{ abi: "arm64-v8a", label: "64-bit" }, { abi: "armeabi-v7a", label: "32-bit" }];

export function waitingNote(row: Waiting): string | null {
  const have = KINDS.find((k) => row.waiting[k.abi]);
  if (!have) return null;
  const missing = KINDS.filter((k) => !row.waiting[k.abi]).map((k) => k.label);
  if (!missing.length) return null;
  return `Version ${row.waiting[have.abi]!.version} is waiting for its ${missing.join(" and ")} file. Phones aren't told about it until both files are here.`;
}
