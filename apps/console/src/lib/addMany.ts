import { useCallback } from "react";
import { useMembers } from "@/components/ui/PersonPicker";
import { errorMessage } from "@/lib/useApi";

/** Names for the people in a picker (by username or person id). Falls back to the key itself. */
export function usePersonNames(valueKey: "username" | "person_id" = "username") {
  const { members } = useMembers();
  return useCallback(
    (key: string) => {
      const found = members.find((m) => (valueKey === "username" ? m.username : m.person_id) === key);
      return found?.display_name || key;
    },
    [members, valueKey],
  );
}

/**
 * Add several people with one request each, through the same endpoint as adding one.
 * When some fail, the thrown error says who was added and who was not and why, and carries
 * `keepValues` so the dialog leaves only the failed people chosen: trying again never adds anyone twice.
 * One person alone fails with the plain server message.
 */
export async function addEach(
  field: string,
  keys: string[],
  nameOf: (key: string) => string,
  send: (key: string) => Promise<unknown>,
): Promise<void> {
  const done: string[] = [];
  const failed: { key: string; why: string }[] = [];
  for (const key of keys) {
    try {
      await send(key);
      done.push(key);
    } catch (failure) {
      failed.push({ key, why: errorMessage(failure) });
    }
  }
  if (!failed.length) return;
  const text =
    keys.length === 1
      ? failed[0].why
      : [
          done.length ? `Added: ${done.map(nameOf).join(", ")}.` : "",
          `Not added: ${failed.map((f) => `${nameOf(f.key)} (${f.why.replace(/\.$/, "")})`).join("; ")}.`,
        ]
          .filter(Boolean)
          .join(" ");
  throw Object.assign(new Error(text), { keepValues: { [field]: failed.map((f) => f.key) } });
}
