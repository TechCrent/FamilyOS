"use client";

/**
 * The Money section of a business or property. Finance is the only place money is kept: this shows what the person may
 * see of the one book it uses and lets them put rent, deposits and repairs in that book. Same answers as the phone.
 * Nothing shows for someone who couldn't know it has money in Finance.
 */
import { useCallback, useEffect, useState, useRef } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { useAmountsShown } from "@/lib/amountsShown";
import { chargeField, chargeToSend } from "./charges";
import { Button } from "@/components/ui/Button";
import { askForm } from "@/components/ui/ask";
import { formatDate } from "@/lib/format";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { errorMessage } from "@/lib/useApi";
import { bookOptionLabel, usedByLine } from "@/lib/placeBooks";
import { fmt, send, today } from "./lib";
import { PlaceSending } from "./sending";
import { PeriodPicker, periodQuery, THIS_MONTH, type Period } from "./PeriodPicker";

type Kind = "business" | "property";
type Book = { exists: true; id?: string; name?: string; currency?: string; can_record?: boolean; used_by_places?: number; accounts?: { id: string; name: string; currency: string; waiting_for?: string | null }[] };
type Item = { id: string; state: "recorded" | "not_yet" | "waiting"; waiting_for?: string | null; amount: string; currency: string; reference?: string | null; finance_reference?: string | null };
type Data = {
  can_link: boolean;
  can_create: boolean;
  shared: boolean;
  book: Book | null;
  figures: { period: string; currencies: { currency: string; in: string; out: string; ended_with: string }[]; deposits_held: { currency: string; amount: string }[] } | null;
  recent: { id: string; date: string; direction: "in" | "out" | "move"; amount: string; currency: string; description: string; account: string; category?: string | null; kind_label?: string }[] | null;
  investments: { id: string; name: string; entity_id: string; currency: string; amount: string | null }[];
  rent?: {
    payments: (Item & { kind: "rent" | "deposit"; paid_on: string; tenant_name: string })[];
    repairs: (Item & { reference: string; description: string })[];
    building?: { currency: string; amount: string }[];
    deposits_held: { tenancy_id: string; tenant_name: string; currency: string; held: string }[];
    deposit_keeps: { id: string; tenant_name: string; currency: string; kept: string; reason: string }[];
  };
};

const LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
const ROW = { padding: "10px 0", borderTop: "1px solid var(--line)" } as const;
/** A returned amount plus a kept amount can't be more than is held. Returns a problem, or null (same checks as the phone). */
function depositProblem(returned: string, kept: string, held: string, reason: string): string | null {
  const back = Number(returned || 0);
  const keep = Number(kept || 0);
  if (!(back >= 0) || !(keep >= 0)) return "An amount can't be less than zero.";
  if (!(back > 0) && !(keep > 0)) return "Write how much is paid back or kept.";
  if (Math.round((back + keep) * 100) > Math.round(Number(held) * 100)) return "That is more than is held.";
  if (keep > 0 && reason.trim().length < 3) return "Say why part of it is kept.";
  return null;
}

/** The group a book belongs to on the Finance overview: Funds, Businesses, Properties or Personal. */
export function groupOfBook(book: { entity_type: string; personal?: boolean; group?: string | null }): "funds" | "businesses" | "properties" | "personal" {
  if (book.group === "funds" || book.group === "businesses" || book.group === "properties" || book.group === "personal") return book.group;
  if (book.personal || book.entity_type === "person") return "personal";
  if (book.entity_type === "business") return "businesses";
  return book.entity_type === "property" ? "properties" : "funds";
}

export function AreaMoney({ kind, id }: { kind: Kind; id: string }) {
  const [d, setD] = useState<Data | null>(null);
  const [gone, setGone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [period, setPeriod] = useState<Period>(THIS_MONTH);
  const [shown, setShown] = useAmountsShown();
  const router = useRouter();
  const base = `/area-money/${kind}/${id}`;

  const latest = useRef(0);
  const load = useCallback(async () => {
    const mine = ++latest.current;
    try {
      const got = await send<Data>(`${base}/?${periodQuery(period)}`, "GET");
      if (mine !== latest.current) return; // the period changed while this one was on its way
      setD(got);
      setError(null);
    } catch (err) {
      if (mine !== latest.current) return;
      const status = (err as { status?: number }).status;
      if (status === 403 || status === 404) setGone(true);
      else setError(errorMessage(err, "Could not load its money"));
    }
  }, [base, period]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  if (gone) return null;
  if (!d) return error ? <Notice tone="error">{error}</Notice> : <LoadState />;
  const book = d.book;
  const canCreate = d.can_create;
  /** A figure, or its currency and stars until the eye is pressed. */
  const money = (amount: string, currency: string, sign = "") => (shown ? `${sign}${fmt(amount, currency)}` : `${currency} *****`);
  const hasAmounts = Boolean(d.figures || d.recent?.length || d.investments?.length || d.rent?.building?.length || d.rent?.payments.length || d.rent?.repairs.length || d.rent?.deposits_held.length || d.rent?.deposit_keeps.length);
  const notYet = (d.rent?.payments.filter((p) => p.state === "not_yet").length ?? 0) + (d.rent?.repairs.filter((r) => r.state === "not_yet").length ?? 0);
  const accountField = (currency?: string) => ({
    name: "account_id", label: "Which account", type: "select" as const, required: true,
    options: (book?.accounts || []).filter((a) => !currency || a.currency === currency).map((a) => ({ value: a.id, label: `${a.name} (${a.currency})${a.waiting_for ? `, ${a.waiting_for} confirms` : ""}` })),
  });
  const after = async (done: string) => { await load(); setInfo(done); };
  const post = (path: string, body: object) => send(`${base}${path}`, "POST", body);

  function create() {
    void askForm({
      title: "Create a book", submitLabel: "Create",
      intro: book ? "Everything already recorded stays in the book it was recorded in." : undefined,
      fields: [
        { name: "name", label: "Name", type: "text", help: "Leave empty to use its own name." },
        ...(book ? [{ name: "reason", label: "Why are you changing it?", type: "textarea" as const, required: true }] : []),
      ],
      onSubmit: async (v) => { await post("/book/", { action: "create", name: v.name, reason: v.reason }); await after("Book created."); },
    });
  }
  async function choose() {
    const { books } = await send<{ books: { id: string; name: string; currency: string; used_by_places?: number }[] }>("/area-money/books-to-use/", "GET");
    if (!books.length) {
      if (canCreate) { create(); return; }
      setInfo("You manage no book that is free to use. A family finance administrator can create one.");
      return;
    }
    void askForm({
      title: book ? "Use another book" : "Use one of my books",
      intro: book ? "Everything already recorded stays in the book it was recorded in." : undefined,
      submitLabel: "Use this book",
      fields: [
        { name: "entity_id", label: "Book", type: "select", required: true, options: books.map((b) => ({ value: b.id, label: bookOptionLabel(b) })) },
        ...(book ? [{ name: "reason", label: "Why are you changing it?", type: "textarea" as const, required: true }] : []),
      ],
      onSubmit: async (v) => { await post("/book/", { action: "use", entity_id: v.entity_id, reason: v.reason }); await after("Its book is set."); },
    });
  }
  function remove() {
    void askForm({
      title: "Remove its book?", intro: "Everything recorded stays in the book. Nothing is deleted.", submitLabel: "Remove", destructive: true,
      fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
      onSubmit: async (v) => { await post("/book/", { action: "remove", reason: v.reason }); await after("Its book was removed."); },
    });
  }
  /** `out`: money leaving (a repair), which may pay a charge; rent and deposits coming in never do. */
  function record(path: string, currency: string, intro: string, day: string, out = false) {
    void askForm({
      title: "Put it in Finance", intro, submitLabel: "Put it in Finance", fields: [accountField(currency), { name: "date", label: "Date", type: "date", required: true, defaultValue: day, max: today() },
        ...(out ? [chargeField({ account: (v) => String(v.account_id || ""), amount: () => amountOf(path), currency })] : [])],
      onSubmit: async (v) => { await post(path, { account_id: v.account_id, date: v.date, ...(out ? chargeToSend(v, String(v.account_id || "")) : {}) }); await after("It is in Finance."); },
    });
  }
  function payBack(h: { tenancy_id: string; tenant_name: string; currency: string; held: string }) {
    void askForm({
      title: `Pay back ${h.tenant_name}'s deposit`, intro: `${money(h.held, h.currency)} is held. Any part you keep becomes income, with the reason.`, submitLabel: "Record it",
      fields: [
        { name: "returned", label: "Paid back", type: "money", currency: h.currency, defaultValue: h.held, help: "Write 0 to keep all of it." },
        { ...accountField(h.currency), when: (v) => Number(v.returned || 0) > 0 },
        { name: "kept", label: "Kept", type: "money", currency: h.currency, help: "Optional." },
        { name: "reason", label: "Why part is kept", type: "textarea", when: (v) => Number(v.kept || 0) > 0 },
        chargeField({ account: (v) => String(v.account_id || ""), amount: (v) => String(v.returned || ""), currency: h.currency, when: (v) => Number(v.returned || 0) > 0 }),
      ],
      onSubmit: async (v) => {
        const problem = depositProblem(v.returned as string, v.kept as string, h.held, (v.reason as string) || "");
        if (problem) throw new Error(problem);
        await post(`/tenancies/${h.tenancy_id}/deposit-return/`, { account_id: v.account_id, returned: v.returned || "0", kept: v.kept || "0", reason: v.reason,
          ...(Number(v.returned || 0) > 0 ? chargeToSend(v, String(v.account_id || "")) : {}) });
        await after("Recorded.");
      },
    });
  }

  function undoKeep(id: string) {
    void askForm({
      title: "Undo keeping this deposit?", intro: "It goes back to being held for the tenant.", submitLabel: "Undo", destructive: true,
      fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
      onSubmit: async (v) => { await post(`/deposit-kept/${id}/undo/`, { reason: v.reason }); await after("Undone."); },
    });
  }

  const amountOf = (path: string) => d.rent?.repairs.find((r) => path === `/repairs/${r.id}/record/`)?.amount || "";
  const open = (item: Item, path: string, intro: string, day: string, out = false) => (item.state === "not_yet" && book?.can_record ? <Button type="button" size="small" variant="secondary" onClick={() => record(path, item.currency, intro, day, out)}>Put in Finance</Button> : null);

  return (
    <section aria-label="Money">
      <div className="section-head">
        <h3>Money</h3>
        {hasAmounts ? <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>{shown ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />} {shown ? "Hide amounts" : "Show amounts"}</Button> : null}
        {d.can_link && book ? <span><Button type="button" size="small" variant="quiet" onClick={() => void choose()}>Change book</Button> {d.can_create ? <><Button type="button" size="small" variant="quiet" onClick={create}>Create a new book</Button> </> : null}<Button type="button" size="small" variant="quiet" onClick={remove}>Remove book</Button></span> : null}
      </div>
      {error ? <Notice tone="error">{error}</Notice> : null}
      {info ? <Notice tone="info">{info}</Notice> : null}
      {!book ? (
        <p className="muted">
          {d.can_link ? "Its money is not in Finance yet. " : "Nobody has set up its money in Finance yet."}
          {d.can_link ? <>{d.can_create ? <Button type="button" size="small" onClick={create}>Create a book</Button> : <span>A family finance administrator can create one. </span>} <Button type="button" size="small" variant="secondary" onClick={() => void choose()}>Use one of my books</Button></> : null}
        </p>
      ) : !book.id ? <p className="muted">Its money is kept in Finance.</p> : (
        <>
          <p><strong>{book.name}</strong> <span className="muted">{d.shared ? "Kept in its business's book" : "Kept in Finance"}{usedByLine(book.used_by_places) ? ` \u00b7 ${usedByLine(book.used_by_places)}` : ""}</span></p>
          {d.figures ? (
            <>
              <PeriodPicker value={period} onChange={setPeriod} />
              <p className="muted small">{d.figures.period}</p>
              {d.figures.currencies.length ? d.figures.currencies.map((c) => (
                <div className="figures four" key={c.currency}>
                  <div className="figure"><p className="figure-label">Money in</p><p className="figure-value num" style={{ color: "var(--success, #1a7f37)" }}>{money(c.in, c.currency, "+")}</p></div>
                  <div className="figure"><p className="figure-label">Money out</p><p className="figure-value num" style={{ color: "var(--danger, #c62828)" }}>{money(c.out, c.currency, "\u2212")}</p></div>
                  <div className="figure"><p className="figure-label">Left</p><p className="figure-value num">{money(c.ended_with, c.currency)}</p></div>
                </div>
              )) : <p className="muted">Nothing moved in this period.</p>}
              {d.shared || (book.used_by_places ?? 0) > 0 ? <p className="muted small">This book is shared. Only this place&apos;s money is shown.</p> : null}
              {d.figures.deposits_held.map((h) => <p key={h.currency} className="muted small">{money(h.amount, h.currency)} is held for tenants now. That is not yours.</p>)}
            </>
          ) : <p className="muted">Its totals are not shown to you.</p>}
          <p className="cluster">
            {book.can_record ? <Button type="button" size="small" variant="secondary" onClick={() => router.push(`/command-centre/finance?id=${book.id}&record=income`)}>Money in</Button> : null}
            {book.can_record ? <Button type="button" size="small" variant="secondary" onClick={() => router.push(`/command-centre/finance?id=${book.id}&record=expense`)}>Money out</Button> : null}
            <Link href={`/command-centre/finance?id=${book.id}`}>Open in Finance</Link>
          </p>
          {d.recent ? (
            d.recent.length ? (
              <ul aria-label="Latest records" style={LIST}>
                {d.recent.map((r) => <li key={r.id} style={ROW}>{formatDate(r.date)} · {r.description || r.kind_label || r.category || "Record"} · {[r.account, r.category].filter(Boolean).join(" · ")} · <span style={{ color: r.direction === "in" ? "var(--success, #1a7f37)" : "var(--danger, #c62828)" }}>{money(r.amount, r.currency, r.direction === "in" ? "+" : "\u2212")}</span></li>)}
              </ul>
            ) : <p className="muted">Nothing recorded yet.</p>
          ) : null}
        </>
      )}
      {d.rent?.building?.map((x) => <p key={x.currency}>Spent on building so far: <strong className="num" style={{ color: shown ? "var(--danger, #c62828)" : undefined }}>{money(x.amount, x.currency, "\u2212")}</strong> <span className="muted small">Not a running cost.</span></p>)}
      {d.rent && (d.rent.payments.length || d.rent.repairs.length || d.rent.deposits_held.length || d.rent.deposit_keeps.length) ? (
        <>
          <h4>Rent, deposits and repairs</h4>
          {notYet ? <p className="muted small">{notYet} {notYet === 1 ? "item is" : "items are"} not in Finance yet.</p> : null}
          {notYet && !book?.can_record ? <p className="muted small">{book ? "You can't record money in its book." : "Set up its book to put these in Finance."}</p> : null}
          <ul style={LIST}>
            {d.rent.payments.map((p) => (
              <li key={p.id} style={ROW}>{p.kind === "deposit" ? "Deposit" : "Rent"} from {p.tenant_name} · {formatDate(p.paid_on)} · {money(p.amount, p.currency)} · {p.state === "recorded" ? `In Finance ${p.reference || ""}` : p.state === "waiting" ? `Waiting for ${p.waiting_for || "the keeper"}` : "Not in Finance yet"}{" "}
                {open(p, `/payments/${p.id}/record/`, p.kind === "deposit" ? "A deposit is money you owe back. It is kept as held, never as income." : "It is recorded once, as Rental income.", p.paid_on)}</li>
            ))}
            {d.rent.repairs.map((r) => (
              <li key={r.id} style={ROW}>Repair {r.reference} · {r.description} · {money(r.amount, r.currency)} · {r.state === "recorded" ? `In Finance ${r.finance_reference || ""}` : r.state === "waiting" ? `Waiting for ${r.waiting_for || "the keeper"}` : "Not in Finance yet"}{" "}
                {open(r, `/repairs/${r.id}/record/`, "It is recorded once, as Property and maintenance.", today(), true)}</li>
            ))}
            {d.rent.deposits_held.map((h) => (
              <li key={h.tenancy_id} style={ROW}>Deposit held for {h.tenant_name} · {money(h.held, h.currency)} {book?.can_record ? <Button type="button" size="small" variant="secondary" onClick={() => payBack(h)}>Pay back</Button> : null}</li>
            ))}
            {d.rent.deposit_keeps.map((k) => (
              <li key={k.id} style={ROW}>Deposit kept from {k.tenant_name} · {money(k.kept, k.currency)} · {k.reason} {book?.can_record ? <Button type="button" size="small" variant="secondary" onClick={() => undoKeep(k.id)}>Undo</Button> : null}</li>
            ))}
          </ul>
        </>
      ) : null}
      <PlaceSending kind={kind} id={id} recordsDirectly={Boolean(book?.can_record)} shown={shown} currency={book?.currency} />
      {d.investments.length ? (
        <>
          <h4>Investments</h4>
          <ul style={LIST}>{d.investments.map((i) => <li key={i.id} style={ROW}><Link href={`/command-centre/finance?view=investments&investment=${i.id}`}>{i.name}</Link>{i.amount ? ` · ${money(i.amount, i.currency)}` : ""}</li>)}</ul>
        </>
      ) : null}
    </section>
  );
}
