/**
 * Add several people with one request each, through the same route as adding one.
 * When some fail, the error says who was added and who was not and why, and carries the
 * ones to keep selected, so trying again never adds anyone twice.
 */
export class PartialAddError extends Error {
  constructor(message: string, readonly keep: string[]) {
    super(message);
    this.name = "PartialAddError";
  }
}

export async function addEach(keys: string[], nameOf: (key: string) => string, send: (key: string) => Promise<unknown>, why: (err: unknown) => string): Promise<void> {
  const done: string[] = [];
  const failed: { key: string; why: string }[] = [];
  for (const key of keys) {
    try {
      await send(key);
      done.push(key);
    } catch (err) {
      failed.push({ key, why: why(err) });
    }
  }
  if (!failed.length) return;
  if (keys.length === 1) throw new PartialAddError(failed[0].why, [failed[0].key]);
  const added = done.length ? `Added: ${done.map(nameOf).join(", ")}. ` : "";
  const missed = failed.map((f) => `${nameOf(f.key)} (${f.why.replace(/\.$/, "")})`).join("; ");
  throw new PartialAddError(`${added}Not added: ${missed}.`, failed.map((f) => f.key));
}
