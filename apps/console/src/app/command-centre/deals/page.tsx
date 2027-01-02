"use client";

/**
 * Deals: the family's one-off deals. The console sees family deals only (a private deal never reaches it), records money, names
 * who runs a deal and asks to delete one. It never owns a deal or approves a payment. Buttons come from the server's `can`.
 */
import { HOME_CURRENCY } from "@/lib/choices";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { Eye, EyeOff } from "lucide-react";
import { DetailHeader } from "@/components/ui/Detail";
import { text } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { SectionNav } from "@/components/ui/SectionNav";
import { Status } from "@/components/ui/Status";
import { RecordDocuments } from "@/components/RecordDocuments";
import { usedByLine } from "@/lib/placeBooks";
import { chooseFamily, PlaceNotes, placeMenu, showPlaceInfo } from "@/components/place/PlaceKit";
import { formatDate } from "@/lib/format";
import { chargeField, chargeToSend } from "../finance/charges";
import type { FundAccount } from "@/lib/fundAccounts";
import { amountProblem, amountText, dealAccounts, movesMoneyOut, createBody, dealCan, dealFacts, hideAmount, HOLDER_CHOICES, moneyChoices, moveTitle, moveTone, signTone, toneClass, toned, SPLIT_CHOICES, STATUS_FILTERS, type DealDetail, type DealRow } from "@/lib/deals";
import { useRecordOpened } from "@/lib/navigation";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { useAmountsShown } from "@/lib/amountsShown";

function deals<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/deals${path}`, { method, token: getToken(), familyGroupId: getFamilyGroupId(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
const today = () => new Date().toISOString().slice(0, 10);

export default function DealsPage() {
  const [rows, setRows] = useState<DealRow[]>([]);
  const [open, setOpen] = useState<DealDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [shown, setShown] = useAmountsShown(); // amounts stay hidden until asked for, as in Finance
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  useRecordOpened("Deal", recordId);

  function select(id: string | null) {
    const query = new URLSearchParams(params.toString());
    if (id) query.set("id", id);
    else query.delete("id");
    query.delete("tab");
    router.replace(query.toString() ? `${pathname}?${query}` : pathname, { scroll: false });
  }
  const load = useCallback(async () => {
    try {
      setRows(await deals<DealRow[]>(status ? `/?status=${status}` : "/"));
    } catch (e) {
      setError(msg(e));
    }
  }, [status]);
  useEffect(() => { if (getToken()) void Promise.resolve().then(load); }, [load]);
  useEffect(() => {
    if (!recordId || !getToken()) return;
    void deals<DealDetail>(`/${recordId}/`).then(setOpen).catch((e) => setError(msg(e)));
  }, [recordId]);

  async function act(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    setInfo(null);
    try {
      const out = await fn();
      if (out && typeof out === "object" && "public_id" in (out as DealDetail)) setOpen(out as DealDetail);
      if (done) setInfo(done);
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  async function start() {
    if (!(await chooseFamily("deal", "Start a deal"))) return;
    void askForm({
      title: "Start a family deal",
      intro: "A family member runs the deal. The console never does. They add the partners.",
      submitLabel: "Make the deal",
      fields: [
        { name: "name", label: "Deal name", type: "text", required: true },
        { name: "run_by_person_id", label: "Who runs it", type: "person", valueKey: "person_id", required: true, help: "A family member who uses the app." },
        { name: "more", label: "More details", type: "checkbox", defaultValue: false },
        { name: "what", label: "What is it?", type: "textarea", when: (v) => v.more === true },
        { name: "currency", label: "Currency", type: "text", defaultValue: HOME_CURRENCY, when: (v) => v.more === true },
        { name: "holder", label: "Who holds the money?", type: "select", defaultValue: "us", options: HOLDER_CHOICES, when: (v) => v.more === true },
        { name: "profit_split", label: "How is the profit shared?", type: "select", defaultValue: "money", options: SPLIT_CHOICES, when: (v) => v.more === true },
        { name: "loss_split", label: "And a loss?", type: "select", defaultValue: "money", options: SPLIT_CHOICES, when: (v) => v.more === true },
        { name: "ends_on", label: "Ends on", type: "date", when: (v) => v.more === true },
      ],
      onSubmit: async (v) => {
        const made = await deals<DealDetail>("/", "POST", createBody({
          name: text(v, "name"), what: text(v, "what"), currency: text(v, "currency"), holder: text(v, "holder"), ends_on: text(v, "ends_on"),
          profit_split: text(v, "profit_split"), loss_split: text(v, "loss_split"), run_by_person_id: text(v, "run_by_person_id"),
        }));
        select(made.id);
        setOpen(made);
        setInfo("Deal made. The person you chose runs it.");
        await load();
      },
    });
  }

  return (
    <div>
      <PageHeader title="Deals" intro="The family's one-off deals." note="You see family deals only. A private deal never shows here. You can record money and choose who runs a deal. You never approve a payment." action={<NewButton onClick={() => void start()}>Start a deal</NewButton>} />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      <div className="filters" role="group" aria-label="Filter deals">
        <SearchSelect aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          {STATUS_FILTERS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </SearchSelect>
        <button type="button" className="link small" onClick={() => void showPlaceInfo("deal")}>What is a deal?</button>
        <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>
          {shown ? <Eye size={16} aria-hidden /> : <EyeOff size={16} aria-hidden />} {shown ? "Hide amounts" : "Show amounts"}
        </Button>
        <span className="filters-count muted">{rows.length} {rows.length === 1 ? "deal" : "deals"}</span>
      </div>
      <ListDetail
        open={Boolean(recordId)}
        onBack={() => { select(null); setOpen(null); }}
        crumb={open && open.id === recordId ? open.name : null}
        placeholder="Choose a deal to open it."
        list={<RecordList label="Family deals" selectedId={recordId} onOpen={select} empty="No deals yet."
          items={rows.map((r) => ({ id: r.id, title: r.name, facts: dealFacts(r, (v) => (shown ? v : hideAmount(v))), status: r.status, statusLabel: r.status_label }))} />}
        detail={open && open.id === recordId ? <DealView d={open} act={act} shown={shown} /> : recordId ? <LoadState label="Loading the deal" /> : null}
      />
    </div>
  );
}

function DealView({ d, act, shown }: { d: DealDetail; shown: boolean; act: (fn: () => Promise<unknown>, done?: string) => Promise<void> }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const sections = [{ id: "overview", label: "Overview" }, { id: "money", label: "Money" }, ...(d.partners.length ? [{ id: "partners", label: "Partners" }] : []), ...(d.partners.length ? [{ id: "documents", label: "Documents" }] : [])];
  const wanted = params.get("tab") || "overview";
  const current = sections.some((s) => s.id === wanted) ? wanted : "overview";
  const setSection = (id: string) => {
    const query = new URLSearchParams(params.toString());
    query.set("tab", id);
    router.replace(`${pathname}?${query}`, { scroll: false });
  };
  const show = (v: string) => (shown ? v : hideAmount(v));
  const plain = (v: string | null | undefined) => show(amountText(v, d.currency));
  /** A profit, a loss or money that came back: coloured, with its sign. */
  const signed = (v: string | null | undefined) => <strong className={`num ${shown ? toneClass(signTone(v)) : ""}`}>{show(toned(v, d.currency, signTone(v)))}</strong>;
  const profit = d.closing?.figures?.profit;
  const reload = () => act(async () => deals<DealDetail>(`/${d.id}/`));

  async function addMoney() {
    let accounts: { id: string; name: string }[] = [];
    if (d.holder === "us" && d.book) {
      try {
        // Only what the server accepts: open places in the deal's currency.
        accounts = dealAccounts((await apiFetch<{ accounts: FundAccount[] }>(`/finance/entities/${d.book.id}/`, { token: getToken(), familyGroupId: getFamilyGroupId() })).accounts, d.currency);
      } catch {
        accounts = [];
      }
    }
    const choices = moneyChoices(d);
    void askForm({
      title: "Add money",
      intro: "Check it, then record it. Nothing is recorded until you do.",
      submitLabel: "Record it",
      fields: [
        { name: "kind", label: "What happened?", type: "select", required: true, defaultValue: choices[0]?.value, options: choices.map((c) => ({ value: c.value, label: `${c.label}: ${c.line}` })) },
        { name: "amount", label: `Amount (${d.currency})`, type: "money", required: true, currency: d.currency },
        { name: "date", label: "Date", type: "date", required: true, defaultValue: today(), max: today() },
        ...(accounts.length ? [{ name: "account_id", label: "Account", type: "select" as const, defaultValue: d.book?.account_id || accounts[0].id, options: accounts.map((a) => ({ value: a.id, label: a.name })) }] : []),
        { name: "note", label: "Note", type: "text" },
        chargeField({ account: (v) => text(v, "account_id"), amount: (v) => text(v, "amount"), currency: d.currency, when: (v) => movesMoneyOut(text(v, "kind")) }),
      ],
      onSubmit: async (v) => {
        const problem = amountProblem(text(v, "amount"));
        if (problem) throw new Error(problem);
        const out = await deals<{ status: string; waiting_for: string | null }>(`/${d.id}/moves/`, "POST", {
          kind: text(v, "kind"), amount: text(v, "amount"), date: text(v, "date"), ...(text(v, "account_id") ? { account_id: text(v, "account_id") } : {}), ...(text(v, "note") ? { note: text(v, "note") } : {}),
          ...(movesMoneyOut(text(v, "kind")) ? chargeToSend(v, text(v, "account_id")) : {}),
        });
        await act(async () => deals<DealDetail>(`/${d.id}/`), out.status === "waiting" ? `Recorded. It counts once ${out.waiting_for || "the account's keeper"} confirms it.` : "Recorded.");
      },
    });
  }
  function chooseRunner() {
    void askForm({
      title: "Who runs it?", intro: d.run_by_name ? `${d.run_by_name} runs it now.` : undefined, submitLabel: "Save",
      fields: [{ name: "run_by_person_id", label: "Who runs it", type: "person", valueKey: "person_id", required: true }],
      onSubmit: async (v) => { await act(async () => deals<DealDetail>(`/${d.id}/`, "PATCH", { run_by_person_id: text(v, "run_by_person_id") }), "Saved."); },
    });
  }

  return (
    <article aria-label={`Deal detail ${d.name}`} className="property">
      <DetailHeader
        title={d.name}
        subtitle={[d.holder_label, d.run_by_name ? `Run by ${d.run_by_name}` : null, d.ends_on ? `Ends ${formatDate(d.ends_on)}` : null, d.public_id].filter(Boolean).join(" · ")}
        status={d.status}
        statusLabel={d.status_label}
        primary={dealCan(d, "add_money") ? <Button type="button" onClick={() => void addMoney()}>Add money</Button> : null}
        menu={<ActionMenu actions={[
          { label: "Who runs it", hidden: !dealCan(d, "change_runner"), onSelect: chooseRunner },
          ...placeMenu(d, "deal", d.id, d.name, (done) => void act(async () => undefined, done)),
        ]} />}
      />
      <PlaceNotes x={d} reload={() => void reload()} />
      <SectionNav crumb={2} label="Deal sections" kind="line" sections={sections} value={current} onChange={setSection} />
      {current === "overview" ? (
        <section aria-label="Overview">
          {d.what ? <p>{d.what}</p> : null}
          <ul className="plain-list">
            <li><span>Money put in</span><strong className="num">{plain(d.put_in_total)}</strong></li>
            <li><span>Money back</span>{signed(d.money_back)}</li>
            {d.expected_return ? <li><span>Expected return</span><strong className="num">{plain(d.expected_return)}</strong></li> : null}
            <li><span>Profit shared</span><strong>{SPLIT_CHOICES.find((s) => s.value === d.profit_split)?.label}</strong></li>
          </ul>
          {d.status === "closing" || d.status === "closed" ? (
            <div className="notice" role="status">
              <p><strong>{d.status === "closed" ? "How it closed" : "Being closed"}</strong></p>
              {d.closing?.figures ? <ul className="plain-list">{d.closing.figures.sides.map((s) => <li key={s.partner_id}><span>{s.name}<span className="muted small block">put in {plain(s.put_in)} · gets {plain(s.gets)}</span></span>{signed(s.share)}</li>)}<li><span>{!shown ? "Profit or loss" : Number(profit) < 0 ? "Loss" : "Profit"}</span>{signed(profit)}</li></ul> : <p className="muted small">The figures are hidden from you.</p>}
              {d.closing?.waiting_for?.length ? <p className="muted small">Waiting for {d.closing.waiting_for.join(", ")}.</p> : null}
              <p className="muted small">The partners and an adult who is not a partner decide. The console is asked only when there is no such adult.</p>
            </div>
          ) : null}
          {(d.disputes || []).map((x, i) => <p key={i} className="muted small">{x.partner} says: {x.note}</p>)}
        </section>
      ) : null}
      {current === "money" ? (
        <section aria-label="Money">
          {d.moves.length ? <ul className="plain-list">{d.moves.map((m) => <li key={m.id}><span><strong>{moveTitle(m)}</strong><span className="muted small block">{[formatDate(m.date), m.recorded_by, m.account_name, m.charge ? `+ ${show(amountText(m.charge, d.currency))} charge` : null, m.note || null, m.undone ? "undone" : m.status !== "recorded" ? m.status_label : null].filter(Boolean).join(" · ")}</span></span><strong className={`num ${shown ? toneClass(moveTone(m, profit)) : ""}`}>{show(toned(m.amount, m.currency, moveTone(m, profit)))}</strong></li>)}</ul> : <p className="empty-line">No money recorded yet.</p>}
          {d.book && usedByLine(d.book.used_by_places) ? <p className="muted small">{usedByLine(d.book.used_by_places)}. Only this deal&apos;s money is shown.</p> : null}
          <p className="muted small">A keeper of the account confirms money that moves. The console never approves a payment.</p>
        </section>
      ) : null}
      {current === "partners" ? (
        <section aria-label="Partners">
          <ul className="plain-list">{d.partners.map((p) => <li key={p.id}><span><strong>{p.name}</strong><span className="muted small block">{[p.ours ? "Our side" : p.family ? "In the family" : "Outside the family", p.percent ? `${p.percent}%` : null, `put in ${plain(p.put_in)}`].filter(Boolean).join(" · ")}</span></span>
            {p.dispute_note ? <Status tone="danger">Disputed</Status> : !p.ours && p.family && !p.agreed ? <Status tone="warning">Asked</Status> : d.status === "closing" ? <Status tone={p.confirmed ? "success" : "warning"}>{p.confirmed ? "Confirmed" : "Waiting"}</Status> : null}</li>)}</ul>
        </section>
      ) : null}
      {current === "documents" ? <RecordDocuments recordType="Deal" recordId={d.id} /> : null}
    </article>
  );
}
