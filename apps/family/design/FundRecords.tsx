/**
 * A fund's History page: every record, newest first, 10 at a
 * time with page numbers, with search and filters (in or out, status, account, person, month).
 * Tapping one shows its details and history.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { View } from "react-native";
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight } from "lucide-react-native";
import { Chips, LinkButton, Meta, PrimaryButton, Row, Rows, Segmented, Sheet, TextField } from "./ui";
import { RecordSheet } from "./RecordSheet";
import { ExpectedActions } from "./ExpectedMoney";
import { EyeButton, useHiddenAmounts } from "./HiddenAmounts";
import { PagedList } from "./PagedList";
import { DateField } from "./DateField";
import { SearchSelect } from "./SearchSelect";
import { ISO_DATE, isoToDisplay } from "@/lib/dates";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { maskFigures, signedMoney, txTone, type Book, type Tx } from "@/lib/finance";
import { useMemberNames } from "@/lib/members";
import { usePaged } from "@/lib/usePaged";
import { chargeNote } from "@/lib/charges";

export const TX_ICON = { in: ArrowDownLeft, out: ArrowUpRight, move: ArrowLeftRight } as const;

const STATUSES = [
  { id: "", label: "Any status" },
  { id: "settled", label: "Happened" },
  { id: "expected", label: "Expected" },
  { id: "awaiting", label: "Waiting for the keeper" },
  { id: "disputed", label: "Disputed" },
  { id: "reversed", label: "Reversed" },
  { id: "cancelled", label: "Cancelled" },
];

// `from` and `to` are days (YYYY-MM-DD), either end optional; the server filters on them.
type Filters = { direction: "" | "in" | "out"; status: string; account: string; person: string; from: string; to: string };
const NONE: Filters = { direction: "", status: "", account: "", person: "", from: "", to: "" };

/** One record as a row: signed, coloured, and its status when it isn't plain "happened". */
export function TxRow({ t, onPress }: { t: Tx; onPress: () => void }) {
  const { shown, mask } = useHiddenAmounts();
  return (
    <Row
      icon={TX_ICON[t.direction] || ArrowLeftRight}
      strong={false}
      title={t.description || t.kind_label}
      meta={[formatDate(t.date), t.category, t.counterparty || null, t.account, t.charge ? maskFigures(chargeNote(t.charge.amount, t.currency), mask) : null].filter(Boolean).join(" · ")}
      aside={t.amount === null ? undefined : mask(signedMoney(t))}
      asideTone={shown ? txTone(t) : "move"}
      status={t.status !== "settled" && (t.status !== "expected" || t.amount === null || !shown) ? { label: t.status === "awaiting" ? "Waiting for the keeper" : labelFor(t.status), tone: t.status === "awaiting" ? "warning" : statusTone(t.status) } : null}
      onPress={onPress}
    />
  );
}

export function FundRecords({ book, base, onChanged, refreshKey }: { book: Book; base: string; onChanged: () => void; refreshKey?: number }) {
  const { members } = useMemberNames();
  const eye = useHiddenAmounts();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Filters>(NONE);
  const [draft, setDraft] = useState<Filters>(NONE);
  const [choosing, setChoosing] = useState(false);
  const [open, setOpen] = useState<Tx | null>(null);
  const [acting, setActing] = useState<Tx | null>(null);
  const [rangeError, setRangeError] = useState<string | null>(null);

  // Wait a moment after typing before searching.
  useEffect(() => {
    const t = setTimeout(() => setSearch(q.trim()), 350);
    return () => clearTimeout(t);
  }, [q]);

  // Built by hand: React Native's URLSearchParams lacks set().
  const parts: [string, string][] = [["q", search], ...Object.entries(filters)];
  const query = parts.filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  const records = usePaged<Tx>(`${base}/transactions/${query ? `?${query}` : ""}`);
  // The fund page reloaded (something was recorded, or a pull to refresh): reload this list too.
  const firstKey = useRef(refreshKey);
  const { reload } = records;
  useEffect(() => {
    if (refreshKey !== firstKey.current) void reload();
  }, [refreshKey, reload]);

  const people = (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name }));
  const count = Object.values(filters).filter(Boolean).length;
  const summary = [
    filters.direction ? (filters.direction === "in" ? "Money in" : "Money out") : null,
    filters.status ? STATUSES.find((s) => s.id === filters.status)?.label : null,
    filters.account ? book.accounts.find((a) => a.id === filters.account)?.name : null,
    filters.person ? people.find((p) => p.id === filters.person)?.label : null,
    filters.from && filters.to ? `${isoToDisplay(filters.from)} to ${isoToDisplay(filters.to)}` : filters.from ? `From ${isoToDisplay(filters.from)}` : filters.to ? `Up to ${isoToDisplay(filters.to)}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <>
      <View style={{ marginTop: 14 }}>
        <TextField label="Search" value={q} onChangeText={setQ} placeholder="What, who, or a reference" returnKeyType="search" />
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: -6, marginBottom: 8, gap: 8 }}>
        <Meta style={{ flex: 1 }}>{count ? summary : "All records, newest first"}</Meta>
        {count ? <LinkButton label="Clear" onPress={() => setFilters(NONE)} /> : null}
        <LinkButton label={count ? `Filters (${count})` : "Filters"} onPress={() => { setDraft(filters); setChoosing(true); }} />
        <EyeButton shown={eye.shown} onToggle={eye.toggle} />
      </View>
      <PagedList load={records} empty={count || search ? "Nothing matches. Try fewer filters." : "No records yet."}>
        {(rows) => (
          <Rows>
            {rows.map((t) => <TxRow key={t.id} t={t} onPress={() => setOpen(t)} />)}
          </Rows>
        )}
      </PagedList>

      <RecordSheet tx={open} base={base} onClose={() => setOpen(null)} onChanged={() => { void records.reload(); onChanged(); }} onAct={(t) => { setOpen(null); setActing(t); }} />
      <ExpectedActions tx={acting} base={base} accounts={book.accounts} onClose={() => setActing(null)} onDone={() => { setActing(null); void records.reload(); onChanged(); }} />

      <Sheet open={choosing} title="Filters" onClose={() => setChoosing(false)}>
        <Segmented
          label="In or out"
          value={draft.direction || "all"}
          onChange={(v) => setDraft((d) => ({ ...d, direction: v === "all" ? "" : (v as "in" | "out") }))}
          options={[{ id: "all", label: "Both" }, { id: "in", label: "Money in" }, { id: "out", label: "Money out" }]}
        />
        <Meta style={{ marginTop: 14, marginBottom: 2 }}>Status</Meta>
        <Chips label="Status" value={draft.status} onChange={(v) => setDraft((d) => ({ ...d, status: v }))} options={STATUSES} />
        <Meta style={{ marginTop: 14, marginBottom: 8 }}>Dates</Meta>
        <DateField label="From" value={draft.from} onChange={(v) => setDraft((d) => ({ ...d, from: v }))} max={ISO_DATE.test(draft.to) ? draft.to : undefined} />
        <DateField label="To" value={draft.to} onChange={(v) => setDraft((d) => ({ ...d, to: v }))} min={ISO_DATE.test(draft.from) ? draft.from : undefined} error={rangeError} />
        {book.accounts.length > 1 ? (
          <SearchSelect label="Account" value={draft.account} anyLabel="Any account" placeholder="Type an account name" onChange={(v) => setDraft((d) => ({ ...d, account: v }))} options={book.accounts.map((a) => ({ id: a.id, label: a.name, meta: [a.institution_name, a.currency].filter(Boolean).join(" · ") }))} />
        ) : null}
        {people.length ? (
          <>
            <SearchSelect label="Person" value={draft.person} anyLabel="Anyone" placeholder="Type a name" onChange={(v) => setDraft((d) => ({ ...d, person: v }))} options={people} />
            <Meta style={{ marginTop: -8, marginBottom: 4 }}>What they recorded, were paid, or paid in.</Meta>
          </>
        ) : null}
        <View style={{ height: 18 }} />
        <PrimaryButton
          label="Show records"
          onPress={() => {
            // Half-typed dates aren't sent: say so instead of quietly ignoring them.
            if ((draft.from && !ISO_DATE.test(draft.from)) || (draft.to && !ISO_DATE.test(draft.to))) return setRangeError("Finish both dates as day/month/year, or clear them.");
            if (draft.from && draft.to && draft.from > draft.to) return setRangeError("The From date is after the To date.");
            setRangeError(null);
            setFilters(draft);
            setChoosing(false);
          }}
        />
        <View style={{ height: 8 }} />
        <LinkButton label="Clear all" onPress={() => { setDraft(NONE); setFilters(NONE); setRangeError(null); setChoosing(false); }} />
      </Sheet>
    </>
  );
}
