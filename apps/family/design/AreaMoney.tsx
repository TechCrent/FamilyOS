/**
 * The Money section of a business or property. Finance is the only place money is
 * kept: this shows what the person may see of the one book it uses, and lets them put its rent, deposits and repairs in
 * that book when they choose. Nothing here is recorded by itself, and what the server doesn't allow is never shown.
 */
import { HOME_CURRENCY } from "@/lib/choices";
import { useState } from "react";
import { Text, View } from "react-native";
import { router } from "expo-router";
import { ArrowDownLeft, ArrowUpRight, Hammer, HardHat, KeyRound, Sprout, Wallet } from "lucide-react-native";
import { ChoiceSheet, type ChoiceField } from "./ChoiceSheet";
import { EyeButton, useHiddenAmounts } from "./HiddenAmounts";
import { PeriodFilter, periodQuery, type PeriodValue } from "./MoneyFilters";
import { ActionSheet, Body, Card, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Skeleton, useToast, type SheetAction } from "./ui";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { PlaceBookActions, usePlacesToSend } from "./PlaceBookSetup";
import { mayOfferSetUp } from "@/lib/submissions";
import { bookChoiceLabel, booksToUseQuery, SHARED_BOOK_LINE } from "@/lib/placeBooks";
import { financeWords, notInFinance, paymentWords, depositProblem, type AreaKind, type AreaMoneyData, type HeldDeposit, type RentItem, type RepairItem } from "@/lib/areaMoney";
import { formatDate, labelFor } from "@/lib/format";
import { money } from "@/lib/finance";
import { chargeFrom } from "@/lib/charges";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { useSession } from "@/lib/session";

type Form = { title: string; intro?: string; fields: ChoiceField[]; submitLabel: string; run: (v: Record<string, string>) => Promise<void> };

const today = () => new Date().toISOString().slice(0, 10);

/** Nothing at all for someone who couldn't know it has money in Finance (the server refuses them). */
export function AreaMoney({ kind, id, name = "", isPrivate = false }: { kind: AreaKind; id: string; name?: string; isPrivate?: boolean }) {
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const hidden = useHiddenAmounts();
  const [period, setPeriod] = useState<PeriodValue>({ period: "this_month", from: "", to: "" });
  const load = useApi<AreaMoneyData>(`/finance/area-money/${kind}/${id}/?${periodQuery(period)}`);
  const [form, setForm] = useState<Form | null>(null);
  const sendable = usePlacesToSend();
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);

  useRefocus(() => void load.reload());

  if (load.forbidden) return null;
  if (load.loading && !load.data) return <><SectionHead title="Money" /><Skeleton rows={2} /></>;
  if (!load.data) return load.error ? <><SectionHead title="Money" /><ErrorNote message={load.error} onRetry={() => void load.reload()} /></> : null;
  const d = load.data;
  const book = d.book;
  const base = `/finance/area-money/${kind}/${id}`;

  async function post(path: string, body: object, done: string) {
    await call(`${base}${path}`, { method: "POST", body: JSON.stringify(body) });
    await load.reload();
    toast(done);
  }

  const accountField = (currency?: string): ChoiceField => ({
    name: "account_id", label: "Which account", kind: "choice", required: true,
    options: (book?.accounts || []).filter((a) => !currency || a.currency === currency).map((a) => ({ id: a.id, label: `${a.name} (${a.currency})${a.waiting_for ? `, ${a.waiting_for} confirms` : ""}` })),
    initial: (book?.accounts || []).find((a) => !currency || a.currency === currency)?.id || "",
  });

  function chooseBook() {
    void call<{ books: { id: string; name: string; currency: string; type: string; used_by_places?: number }[] }>(`/finance/area-money/books-to-use/${booksToUseQuery(kind, id)}`).then(({ books }) => {
      const changing = Boolean(book);
      setForm({
        title: changing ? "Use another book" : "Use one of my books",
        intro: changing ? "Everything already recorded stays in the book it was recorded in." : "Pick one of the books you manage.",
        submitLabel: "Use this book",
        fields: [
          { name: "entity_id", label: "Book", kind: "choice", required: true, options: books.map((b) => ({ id: b.id, label: bookChoiceLabel(b) })), initial: books[0]?.id || "" },
          ...(changing ? [{ name: "reason", label: "Why are you changing it?", required: true, multiline: true } as ChoiceField] : []),
        ],
        run: (v) => post("/book/", { action: "use", entity_id: v.entity_id, reason: v.reason }, "Its book is set."),
      });
      if (!books.length) toast("You manage no other book that is free to use. Create a new one instead.");
    }).catch(() => toast("Could not load your books."));
  }

  const optionsMenu = () => setMenu({
    title: "Its Finance book",
    actions: [
      { label: "Use one of my books", onPress: chooseBook },
      { label: "Create a new book", onPress: () => setForm({ title: "Create a book", submitLabel: "Create", fields: [{ name: "name", label: "Name", initial: "", hint: "Leave empty to use its own name." }], run: (v) => post("/book/", { action: "create", name: v.name, reason: v.reason || "Changed its book" }, "Book created.") }) },
      ...(book ? [{ label: "Remove its book", destructive: true, onPress: () => setForm({ title: "Remove its book?", intro: "Everything recorded stays in the book. Nothing is deleted.", submitLabel: "Remove", fields: [{ name: "reason", label: "Why?", required: true, multiline: true }], run: (v) => post("/book/", { action: "remove", reason: v.reason }, "Its book was removed.") }) }] : []),
    ],
  });

  /** The bank or mobile money charge, for money that leaves the chosen account. */
  const chargeField = (amount: (v: Record<string, string>) => string, currency: string, when?: (v: Record<string, string>) => boolean): ChoiceField => (
    { name: "charge", label: "Charge", kind: "charge", when, charge: { account: (v) => v.account_id, amount, currency } });

  function putInFinance(item: RentItem | RepairItem, isRepair: boolean) {
    const what = isRepair ? "repair" : paymentWords(item as RentItem).toLowerCase();
    setForm({
      title: isRepair ? "Put this repair in Finance" : `Put this ${what} in Finance`,
      intro: isRepair ? "It is recorded once, as Property and maintenance." : (item as RentItem).kind === "deposit" ? "A deposit is money you owe back. It is kept as held for the tenant, never as income." : "It is recorded once, as Rental income.",
      submitLabel: "Put it in Finance",
      fields: [accountField(item.currency), { name: "date", label: "Date", kind: "date", required: true, initial: isRepair ? today() : (item as RentItem).paid_on },
        ...(isRepair ? [chargeField(() => item.amount, item.currency)] : [])],
      run: (v) => post(isRepair ? `/repairs/${item.id}/record/` : `/payments/${item.id}/record/`, { account_id: v.account_id, date: v.date, ...(isRepair ? chargeFrom(v) : {}) }, "It is in Finance."),
    });
  }

  function payBack(h: HeldDeposit) {
    setForm({
      title: `Pay back ${h.tenant_name}'s deposit`,
      intro: `${money(h.held, h.currency)} is held. Any part you keep becomes income, with the reason.`,
      submitLabel: "Record it",
      fields: [
        { name: "returned", label: `Paid back (${h.currency})`, money: true, initial: h.held, hint: "Write 0 to keep all of it." },
        { ...accountField(h.currency), when: (v) => Number(v.returned || 0) > 0 },
        { name: "kept", label: `Kept (${h.currency})`, money: true, hint: "Optional." },
        chargeField((v) => v.returned || "", h.currency, (v) => Number(v.returned || 0) > 0),
        { name: "reason", label: "Why part is kept", multiline: true, when: (v) => Number(v.kept || 0) > 0 },
      ],
      run: async (v) => {
        const problem = depositProblem(v.returned, v.kept, h.held, v.reason || "");
        if (problem) throw new Error(problem);
        await post(`/tenancies/${h.tenancy_id}/deposit-return/`, { account_id: v.account_id, returned: v.returned || "0", kept: v.kept || "0", reason: v.reason, ...chargeFrom(v) }, "Recorded.");
      },
    });
  }

  function undoKeep(id: string) {
    setForm({
      title: "Undo keeping this deposit?", intro: "It goes back to being held for the tenant.", submitLabel: "Undo",
      fields: [{ name: "reason", label: "Why?", required: true, multiline: true }],
      run: (v) => post(`/deposit-kept/${id}/undo/`, { reason: v.reason }, "Undone."),
    });
  }

  const todo = notInFinance(d);
  const figure = (label: string, value: string, tone?: "in" | "out") => (
    <View style={{ flex: 1, padding: 12 }}>
      <Meta>{label}</Meta>
      <Text style={{ color: tone === "in" ? colors.success : tone === "out" ? colors.danger : colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{hidden.mask(value)}</Text>
    </View>
  );

  return (
    <>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <View style={{ flex: 1 }}><SectionHead title="Money" /></View>
        {d.figures ? <EyeButton shown={hidden.shown} onToggle={hidden.toggle} /> : null}
      </View>

      <PlaceBookActions kind={kind} id={id} name={name} currency={book?.currency || HOME_CURRENCY} isPrivate={isPrivate} canRecord={Boolean(book?.can_record)} hasBook={Boolean(book)} onDone={() => load.reload()} from={sendable} />

      {!book ? (
        <Card style={{ padding: 16, gap: 10 }}>
          <Body>{d.can_link ? "Its money is not in Finance yet." : "Nobody has set up its money in Finance yet."}</Body>
          {d.can_link ? (
            <>
              {mayOfferSetUp(sendable.places, kind, id) ? null : d.can_create ? (
                <PrimaryButton label="Create a book" onPress={() => setForm({ title: "Create a book", submitLabel: "Create", fields: [{ name: "name", label: "Name", hint: "Leave empty to use its own name." }], run: (v) => post("/book/", { action: "create", name: v.name }, "Book created.") })} />
              ) : <Meta>A family finance administrator can create one.</Meta>}
              <SecondaryButton label="Use one of my books" onPress={chooseBook} />
            </>
          ) : null}
        </Card>
      ) : !book.id ? (
        <Card style={{ padding: 16, gap: 10 }}>
          <Body>{d.shared ? "Its money is kept in its business's book." : "Its money is kept in Finance."}</Body>
          {d.can_link ? <SecondaryButton label="Change or remove its book" onPress={optionsMenu} /> : null}
        </Card>
      ) : (
        <>
          <Card style={{ padding: 14, gap: 8 }}>
            <Body style={{ fontFamily: FONT.bold }}>{book.name}</Body>
            {d.figures ? (
              <>
                <PeriodFilter value={period} onChange={setPeriod} />
                <Meta>{d.figures.period}</Meta>
                {d.figures.currencies.length ? d.figures.currencies.map((c) => (
                  <Card key={c.currency}>
                    <View style={{ flexDirection: "row" }}>{figure("Money in", `+${money(c.in, c.currency)}`, "in")}{figure("Money out", `\u2212${money(c.out, c.currency)}`, "out")}</View>
                    <View style={{ flexDirection: "row" }}>{figure(period.period === "this_month" ? "Left now" : "Left at the end", money(c.ended_with, c.currency))}</View>
                  </Card>
                )) : <Meta>Nothing moved in this period.</Meta>}
                {d.shared ? <Meta>{SHARED_BOOK_LINE}</Meta> : null}
                {d.figures.deposits_held.map((h) => <Meta key={h.currency}>{`${hidden.mask(money(h.amount, h.currency))} is held for tenants now. That is not yours.`}</Meta>)}
              </>
            ) : <Meta>Its totals are not shown to you.</Meta>}
            <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
              {book.can_record ? <SecondaryButton label="Money in" onPress={() => router.push({ pathname: "/book/[id]", params: { id: book.id!, record: "income", place: `${kind}:${id}` } })} /> : null}
              {book.can_record ? <SecondaryButton label="Money out" onPress={() => router.push({ pathname: "/book/[id]", params: { id: book.id!, record: "expense", place: `${kind}:${id}` } })} /> : null}
              <SecondaryButton label="Open in Finance" onPress={() => router.push({ pathname: "/book/[id]", params: { id: book.id! } })} />
              {d.can_link ? <SecondaryButton label="Change book" onPress={optionsMenu} /> : null}
            </View>
          </Card>

          {d.recent ? (
            <>
              <SectionHead title="Latest records" />
              {d.recent.length ? (
                <Rows>
                  {d.recent.map((r) => (
                    <Row key={r.id} icon={r.direction === "in" ? ArrowDownLeft : ArrowUpRight} strong={false} title={r.description || r.kind_label}
                      meta={[r.account, r.category, formatDate(r.date)].filter(Boolean).join(" \u00b7 ")}
                      aside={hidden.mask(`${r.direction === "in" ? "+" : "\u2212"}${money(r.amount, r.currency)}`)} asideTone={r.direction === "in" ? "in" : "out"} />
                  ))}
                </Rows>
              ) : <Empty icon={Wallet}>Nothing recorded yet.</Empty>}
            </>
          ) : null}
        </>
      )}

      {d.rent?.building?.length ? (
        <View style={{ marginTop: 12 }}>
          <Rows>
            {d.rent.building.map((x) => <Row key={x.currency} icon={HardHat} title="Spent on building so far" meta="Not a running cost" arrow={false} aside={hidden.mask(`\u2212${money(x.amount, x.currency)}`)} asideTone={hidden.shown ? "out" : "move"} />)}
          </Rows>
        </View>
      ) : null}

      {d.rent && (d.rent.payments.length || d.rent.repairs.length || d.rent.deposits_held.length) ? (
        <>
          <SectionHead title="Rent, deposits and repairs" aside={todo.payments.length + todo.repairs.length ? `${todo.payments.length + todo.repairs.length} not in Finance yet` : undefined} />
          <Rows>
            {d.rent.payments.map((p) => (
              <Row key={p.id} icon={KeyRound} strong={false} title={`${paymentWords(p)} from ${p.tenant_name}`}
                meta={[formatDate(p.paid_on), financeWords(p, p.reference)].join(" \u00b7 ")}
                aside={hidden.mask(money(p.amount, p.currency))} onPress={p.state === "not_yet" && book?.can_record ? () => putInFinance(p, false) : undefined}
                status={p.state === "not_yet" ? { label: "Not in Finance yet", tone: "warning" } : p.state === "waiting" ? { label: financeWords(p, p.reference), tone: "info" } : null} />
            ))}
            {d.rent.repairs.map((r) => (
              <Row key={r.id} icon={Hammer} strong={false} title={`Repair ${r.reference}`} meta={[r.description, financeWords(r, r.finance_reference)].join(" \u00b7 ")}
                aside={hidden.mask(money(r.amount, r.currency))} onPress={r.state === "not_yet" && book?.can_record ? () => putInFinance(r, true) : undefined}
                status={r.state === "not_yet" ? { label: "Not in Finance yet", tone: "warning" } : r.state === "waiting" ? { label: financeWords(r, r.finance_reference), tone: "info" } : null} />
            ))}
            {d.rent.deposits_held.map((h) => (
              <Row key={h.tenancy_id} icon={KeyRound} strong={false} title={`Deposit held for ${h.tenant_name}`} meta="Owed back to the tenant" aside={hidden.mask(money(h.held, h.currency))}
                onPress={book?.can_record ? () => payBack(h) : undefined} />
            ))}
            {d.rent.deposit_keeps.map((k) => (
              <Row key={k.id} icon={KeyRound} strong={false} title={`Deposit kept from ${k.tenant_name}`} meta={k.reason} aside={hidden.mask(money(k.kept, k.currency))}
                onPress={book?.can_record ? () => undoKeep(k.id) : undefined} />
            ))}
          </Rows>
          {!book?.can_record && (todo.payments.length || todo.repairs.length) ? <Meta style={{ marginTop: 6 }}>{book ? "You can't record money in its book." : "Set up its book to put these in Finance."}</Meta> : null}
        </>
      ) : null}

      {d.investments.length ? (
        <>
          <SectionHead title="Investments" aside={d.investments.length} />
          <Rows>
            {d.investments.map((i) => (
              <Row key={i.id} icon={Sprout} strong={false} title={i.name} meta={labelFor("investment")} aside={i.amount ? hidden.mask(money(i.amount, i.currency)) : undefined}
                onPress={() => router.push({ pathname: "/investment/[id]", params: { id: i.id } })} />
            ))}
          </Rows>
        </>
      ) : null}

      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        onSubmit={async (v) => { await form?.run(v); }} onClose={() => setForm(null)} />
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
    </>
  );
}
