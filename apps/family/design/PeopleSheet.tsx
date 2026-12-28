import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { PartialAddError } from "@/lib/addMany";
import { Appear } from "./Motion";
import type { Person } from "./forms";
import { Body, CheckRow, ErrorNote, Meta, PrimaryButton, Sheet, TextField } from "./ui";

/**
 * Choose several family members at once, with a search box. People who are already there stay in the
 * list, greyed, and cannot be chosen. After a partly done add only the people who failed stay chosen.
 */
export function PeopleSheet({
  open,
  title,
  intro,
  people,
  taken = [],
  submitLabel,
  onSubmit,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  intro?: string;
  people: Person[];
  /** Usernames (or the picker's own keys) already there. */
  taken?: string[];
  submitLabel: (count: number) => string;
  onSubmit: (keys: string[]) => Promise<void>;
  onClose: () => void;
  children?: React.ReactNode;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setQ("");
      setChosen([]);
      setError(null);
    }
  }, [open]);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase().replace(/^@/, "");
    return people.filter((p) => !needle || p.name.toLowerCase().includes(needle) || (p.meta === undefined && p.username.toLowerCase().includes(needle)));
  }, [people, q]);

  async function submit() {
    if (!chosen.length) return setError("Choose at least one person.");
    setBusy(true);
    setError(null);
    try {
      await onSubmit(chosen);
      onClose();
    } catch (err) {
      if (err instanceof PartialAddError) setChosen(err.keep);
      setError(err instanceof PartialAddError ? err.message : errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title={title} onClose={onClose} footer={(
      <>
        {error ? <ErrorNote message={error} /> : null}
        <PrimaryButton label={submitLabel(chosen.length)} onPress={() => void submit()} busy={busy} disabled={!chosen.length} />
      </>
    )}>
      {intro ? <Body tone="secondary" style={{ marginBottom: 12 }}>{intro}</Body> : null}
      <TextField label="Search" value={q} onChangeText={setQ} autoCapitalize="none" placeholder="Name or username" />
      {shown.map((p, i) => {
        const already = taken.includes(p.username);
        return (
          <Appear key={p.username} index={Math.min(i, 8)}>
            <CheckRow
              label={p.name}
              meta={already ? "Already added" : p.meta === undefined ? `@${p.username}` : p.meta}
              checked={already || chosen.includes(p.username)}
              disabled={already}
              onToggle={() => setChosen((cur) => (cur.includes(p.username) ? cur.filter((x) => x !== p.username) : [...cur, p.username]))}
            />
          </Appear>
        );
      })}
      {!shown.length ? <Meta>No one matches.</Meta> : null}
      {children}
    </Sheet>
  );
}
