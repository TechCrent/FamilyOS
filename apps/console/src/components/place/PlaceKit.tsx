"use client";

/**
 * Businesses and properties, private or family: the pieces both console pages share. The server sends what is allowed
 * (`can`, `request.decisions`); a button shows only when the server would accept it. Every field is optional, because an
 * older server doesn't send it.
 */
import Link from "next/link";
import { Info } from "lucide-react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import type { MenuAction } from "@/components/ui/ActionMenu";
import { text, type FormValues } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDate } from "@/lib/format";
import { goesAheadLine, changeView, deleteView, frozenWords, placeCan, privacyLabel, requestActions, TARGET_TYPE, type PlaceFields, type PlaceInfo, type PlaceOptions, type PlaceThing } from "@/lib/place";

export function places<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/places${path}`, { method, token: getToken(), familyGroupId: getFamilyGroupId(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

/** The (i) text for one kind of record, from the one list the server keeps. */
export async function showPlaceInfo(key: string): Promise<void> {
  try {
    const item = (await places<PlaceInfo[]>("/info/")).find((i) => i.key === key);
    if (!item) return void (await askConfirm("There is nothing to read about this yet.", { title: "What is this?", confirmLabel: "OK" }));
    const lines = [item.what, item.when && `Use it when: ${item.when}`, item.when_not && `Don't use it when: ${item.when_not}`, item.example && `For example: ${item.example}`];
    await askConfirm(lines.filter(Boolean).join("\n\n"), { title: item.title, confirmLabel: "OK" });
  } catch (err) {
    await askConfirm(msg(err), { title: "What is this?", confirmLabel: "OK" });
  }
}

/**
 * The first step of registering. The console registers family records only: it never owns one, and a private one is
 * registered by its owner. The choice still shows, with its (i), so the console reads what it is choosing.
 */
export async function chooseFamily(noun: "business" | "property" | "deal", title?: string): Promise<boolean> {
  const out = await askForm({
    title: title || `Register a ${noun}`,
    intro: "The console registers family records. A private one is registered by its owner, on their phone.",
    submitLabel: "Next",
    fields: [{
      name: "choice", label: "Who is it for?", type: "custom", defaultValue: "family", required: true,
      render: () => (
        <div className="stack">
          <div className="cluster">
            <strong>Family</strong>
            <span className="muted small">{noun === "deal" ? "The family can see it. An adult approves the figures when it closes." : "The family can see it. Someone approves it first."}</span>
            <button type="button" className="link small" aria-label="What is a family record?" onClick={() => void showPlaceInfo(`${noun}_family`)}><Info size={16} aria-hidden="true" /></button>
          </div>
          <div className="cluster">
            <strong>Private</strong>
            <span className="muted small">Only its owner sees it. Nobody has to approve it.</span>
            <button type="button" className="link small" aria-label="What is a private record?" onClick={() => void showPlaceInfo(`${noun}_private`)}><Info size={16} aria-hidden="true" /></button>
          </div>
        </div>
      ),
    }],
  });
  return Boolean(out);
}

/** Under the title: the small Private or Family label, who owns it, a frozen notice, and what waits with only the actions on offer. */
export function PlaceNotes({ x, reload }: { x: PlaceFields; reload: () => void }) {
  const label = privacyLabel(x);
  const owner = x.mine ? "Yours" : x.owner_name ? `Owner: ${x.owner_name}` : null;
  const frozen = frozenWords(x.frozen);
  const r = x.request;
  const acts = requestActions(r);
  async function again() {
    if (!r) return;
    await askForm({
      title: "Send it again", submitLabel: "Send", fields: [{ name: "note", label: "What did you add or change?", type: "textarea", required: true }],
      onSubmit: async (v) => { await places(`/requests/${r.id}/resubmit/`, "POST", { note: text(v, "note") }); reload(); },
    });
  }
  async function takeBack() {
    if (!r || !(await askConfirm("Nothing will change.", { title: "Take it back?", confirmLabel: "Take it back", destructive: true }))) return;
    try {
      await places(`/requests/${r.id}/withdraw/`, "POST", {});
    } catch (err) {
      await askConfirm(msg(err), { title: "Could not do that", confirmLabel: "OK" });
    }
    reload();
  }
  if (!label && !owner && !frozen && !r) return null;
  return (
    <div className="place-notes">
      {label || owner ? <p className="cluster">{label ? <Status>{label}</Status> : null}{owner ? <span className="muted small">{owner}</span> : null}</p> : null}
      {frozen ? <p className="notice" role="status">{frozen}</p> : null}
      {r && acts ? (
        <div className="notice" role="status">
          <p><Status tone={r.status === "sent_back" ? "warning" : "neutral"}>{r.status_label}</Status>{r.note ? ` ${r.note}` : ""}</p>
          {goesAheadLine(r, formatDate) ? <p className="muted small">{goesAheadLine(r, formatDate)}</p> : null}
          <div className="cluster">
            {acts.answerId ? <Link className="ui-btn small" href={`/command-centre/approvals?id=${encodeURIComponent(acts.answerId)}`}>Answer it</Link> : null}
            {acts.resubmit ? <Button type="button" size="small" onClick={() => void again()}>Send it again</Button> : null}
            {acts.withdraw ? <Button type="button" size="small" variant="secondary" onClick={() => void takeBack()}>Take it back</Button> : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

const ASK = {
  delete: { title: (n: string) => `Delete ${n}?`, submit: "Ask to delete", reason: "Why?", destructive: true, done: "Asked. You'll be told when it's answered." },
  to_family: { title: (n: string) => `Make ${n} a family record?`, submit: "Ask to make it family", reason: "Why?", destructive: false, done: "Asked. It stays usable meanwhile." },
  to_private: { title: (n: string) => `Make ${n} private?`, submit: "Ask to make it private", reason: "Why?", destructive: false, done: "Asked. You'll be told when it's answered." },
} as const;
export type AskKind = keyof typeof ASK;

/** Delete, make family or make private: the server's words, what blocks it, who else decides, then the request. */
export async function askPlaceRequest(kind: AskKind, thing: PlaceThing, id: string, name: string, done: (text: string) => void): Promise<void> {
  const spec = ASK[kind];
  let options: PlaceOptions;
  try {
    options = await places<PlaceOptions>(`/requests/options/?kind=${kind}&target_type=${TARGET_TYPE[thing]}&target_id=${encodeURIComponent(id)}`);
  } catch (err) {
    await askConfirm(msg(err), { title: name, confirmLabel: "OK" });
    return;
  }
  const v = kind === "to_family" ? changeView(options) : deleteView(options);
  if (!v.ready) return;
  if (v.blocked) {
    await askConfirm(v.problems.join("\n"), { title: kind === "delete" ? `Not yet: ${name}` : `Not now: ${name}`, confirmLabel: "OK" });
    return;
  }
  const alone = v.alone === "now";
  await askForm({
    title: spec.title(name),
    intro: v.words || undefined,
    submitLabel: alone && kind === "delete" ? "Delete it" : spec.submit,
    destructive: spec.destructive,
    fields: [
      ...(v.pickAdult ? [{ name: "approver", label: "Who else decides?", type: "select" as const, required: true, options: v.adults.map((a) => ({ value: a.id, label: a.name })) }] : []),
      { name: "reason", label: alone ? "Note (optional)" : spec.reason, type: "textarea", required: !alone },
    ],
    onSubmit: async (values: FormValues) => {
      const approver = v.pickAdult ? text(values, "approver") : v.soleAdult;
      await places("/requests/", "POST", { kind, target_type: TARGET_TYPE[thing], target_id: id, reason: text(values, "reason"), ...(approver ? { approver_id: approver } : {}) });
      done(alone ? "Done." : spec.done);
    },
  });
}

/** The place actions for a record's menu: only those the server lists. */
export function placeMenu(x: PlaceFields, thing: PlaceThing, id: string, name: string, done: (text: string) => void): MenuAction[] {
  return [
    { label: "Make it family", hidden: !(placeCan(x, "make_family") || placeCan(x, "choose_family")), onSelect: () => void askPlaceRequest("to_family", thing, id, name, done) },
    { label: "Make it private", hidden: !(placeCan(x, "make_private") || placeCan(x, "choose_private")), onSelect: () => void askPlaceRequest("to_private", thing, id, name, done) },
    { label: "Delete", hidden: !placeCan(x, "delete"), destructive: true, onSelect: () => void askPlaceRequest("delete", thing, id, name, done) },
  ];
}
