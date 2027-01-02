/** Who else may open or work on a property, for its owner: the whole of it, or one building, floor or room. The server decides who may. */
import { useState } from "react";
import { View } from "react-native";
import { UserRound } from "lucide-react-native";
import { ActionSheet, Body, Dropdown, Empty, Meta, PrimaryButton, Row, Rows, SectionHead, Sheet, TextField, ToggleRow } from "./ui";
import { DateField } from "./DateField";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { useMemberNames } from "@/lib/members";
import { accessPayload, accessProblem, accessWords, rightsFor, type AccessForm } from "@/lib/propertyAccess";
import { partNames, type Part } from "@/lib/propertyParts";
import type { AccessGrant } from "@/lib/property";

const EMPTY: AccessForm = { who: "", part: "", rights: ["view"], purpose: "", until: "" };
/** Reception can stand alone; every other right goes with "See it". */
const withView = (rights: string[], id: string, on: boolean) => {
  const next = on ? [...rights, id] : rights.filter((x) => x !== id);
  return next.length || id !== "view" ? next : rights;
};

export function PropertyAccess({ grants, parts, send }: { grants: AccessGrant[]; parts: Part[]; send: (path: string, body: object, done: string) => Promise<void> }) {
  const { members, me, nameOf } = useMemberNames();
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<AccessForm>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [menu, setMenu] = useState<AccessGrant | null>(null);
  const [removing, setRemoving] = useState<AccessGrant | null>(null);
  const live = grants.filter((g) => !g.revoked);
  const places = partNames(parts);
  const set = (change: Partial<AccessForm>) => {
    setForm((f) => ({ ...f, ...change }));
    setError(null);
  };
  async function give() {
    const problem = accessProblem(form);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await send("actions/grant/", accessPayload(form), "Done.");
      setAdding(false);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  const people = (members.data || []).filter((m) => m.username && m.username !== me && !m.is_deceased).map((m) => ({ id: m.username as string, label: m.display_name }));
  return (
    <>
      <SectionHead title="Who else has access" aside={live.length || undefined} action={{ label: "Give access", onPress: () => { set(EMPTY); setAdding(true); } }} />
      {live.length ? (
        <Rows>
          {live.map((g) => <Row key={g.id} icon={UserRound} strong={false} title={nameOf(g.grantee)} meta={accessWords(g, places)} onPress={() => setMenu(g)} />)}
        </Rows>
      ) : <Empty icon={UserRound}>Nobody else.</Empty>}
      <ActionSheet open={Boolean(menu)} title={menu ? nameOf(menu.grantee) : ""} onClose={() => setMenu(null)}
        actions={menu ? [{ label: "Take access away", destructive: true, onPress: () => setRemoving(menu) }] : []} />
      <ReasonSheet open={Boolean(removing)} title="Take access away?" prompt="Why?" submitLabel="Take it away" destructive onClose={() => setRemoving(null)}
        onSubmit={async (reason) => { if (removing) await send("actions/revoke/", { grant_id: removing.id, reason }, "Done."); }} />
      <Sheet open={adding} title="Give access" onClose={() => setAdding(false)}>
        <View style={{ gap: 12, paddingBottom: 8 }}>
          <View><Meta style={{ marginBottom: 6 }}>Who</Meta><Dropdown label="Who" value={form.who} placeholder="Choose someone" onChange={(who) => set({ who })} options={people} /></View>
          {places.length ? (
            <View>
              <Meta style={{ marginBottom: 6 }}>Where</Meta>
              <Dropdown label="Where" value={form.part} placeholder="The whole property" onChange={(part) => set({ part, rights: form.rights.filter((r) => rightsFor(part).some((x) => x.id === r)) })}
                options={[{ id: "", label: "The whole property" }, ...places.map((x) => ({ id: x.value, label: x.label }))]} />
            </View>
          ) : null}
          <View>
            <Meta style={{ marginBottom: 6 }}>What they can do</Meta>
            {rightsFor(form.part).map((r) => (
              <ToggleRow key={r.id} label={r.label} value={form.rights.includes(r.id)} disabled={r.id === "view" && form.rights.length === 1}
                onChange={(on: boolean) => set({ rights: withView(form.rights, r.id, on) })} />
            ))}
          </View>
          <TextField label="What is it for?" value={form.purpose} onChangeText={(purpose) => set({ purpose })} />
          <DateField label="Until" hint="Optional." value={form.until} onChange={(until) => set({ until })} />
          {error ? <Body tone="danger">{error}</Body> : null}
          <PrimaryButton label="Give access" onPress={() => void give()} busy={busy} />
        </View>
      </Sheet>
    </>
  );
}
