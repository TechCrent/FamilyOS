import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { UserMinus, UserPlus } from "lucide-react-native";
import { Card, Chips, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, TextField, useToast } from "@/design/ui";
import { PersonSheet } from "@/design/forms";
import { Appear } from "@/design/Motion";
import { DateField } from "@/design/DateField";
import { errorText } from "@/lib/api";
import { toDateParam } from "@/lib/format";
import type { Entity } from "@/lib/finance";
import { ACCESS, FREQUENCIES, KINDS, RETURNS, checkNew } from "@/lib/investments";
import type { FamilyOverview, Member } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Ward = { child: { id: string; name: string }; looks_after?: boolean };
type Choice = { id: string; label: string; personal: boolean; person?: string };
/** Someone's own book that doesn't exist yet: it's set up when the investment is saved. */
const NEW = "new:";

type Book = Entity & { accounts: { id: string; name: string; currency: string; status: string }[] };

/**
 * Add an investment: what it is, where the money went,
 * when and how much, who invested, the expected return and when the money can be taken.
 * Kept short: coins, documents and the rest can be added later from the console or the investment.
 */
export default function NewInvestmentScreen() {
  const { call } = useSession();
  const toast = useToast();
  const books = useApi<Entity[]>("/finance/entities/");
  const members = useApi<Member[]>("/families/members/?with_generation=false");
  const overview = useApi<FamilyOverview>("/families/overview/");
  const platforms = useApi<string[]>("/finance/investments/platforms/");
  const wards = useApi<Ward[]>("/finance/children/");
  const { person: forPerson } = useLocalSearchParams<{ person?: string }>();
  const me = overview.data?.me.person_id;
  // Your own money first, then the children whose money you look after, then the funds you manage.
  const writable = useMemo<Choice[]>(() => {
    const open = (books.data || []).filter((b) => b.access.manage && !b.access.minor);
    const own = open.filter((b) => b.access.owner);
    const minded = open.filter((b) => b.access.guardian);
    const kids = (wards.data || []).filter((w) => w.looks_after);
    return [
      ...own.map((b) => ({ id: b.id, label: b.name, personal: true, person: me })),
      ...(me && !own.length ? [{ id: NEW + me, label: "My own money", personal: true, person: me }] : []),
      ...kids.flatMap((w) => {
        const theirs = minded.filter((b) => b.owner_id === w.child.id);
        return theirs.length ? theirs.map((b) => ({ id: b.id, label: `${w.child.name}: ${b.name}`, personal: true, person: w.child.id }))
          : [{ id: NEW + w.child.id, label: `${w.child.name}'s money`, personal: true, person: w.child.id }];
      }),
      ...open.filter((b) => !b.personal).map((b) => ({ id: b.id, label: b.name, personal: false })),
    ];
  }, [books.data, wards.data, me]);
  const known = Boolean(books.data && overview.data && (wards.data || wards.error));

  const [bookId, setBookId] = useState("");
  const book = useApi<Book>(bookId && !bookId.startsWith(NEW) ? `/finance/entities/${bookId}/` : null);
  const [kind, setKind] = useState<string>("tbill");
  const [kindOther, setKindOther] = useState("");
  const [name, setName] = useState("");
  const [platform, setPlatform] = useState("");
  const [amount, setAmount] = useState("");
  const [investedOn, setInvestedOn] = useState(toDateParam(new Date()));
  const [paidFrom, setPaidFrom] = useState("");
  const [returnKind, setReturnKind] = useState<string>("not_agreed");
  const [returnValue, setReturnValue] = useState("");
  const [access, setAccess] = useState<string>("not_agreed");
  const [maturityOn, setMaturityOn] = useState("");
  const [firstPayoutOn, setFirstPayoutOn] = useState("");
  const [frequency, setFrequency] = useState<string>("monthly");
  const [payoutAmount, setPayoutAmount] = useState("");
  const [lockInUntil, setLockInUntil] = useState("");
  const [investors, setInvestors] = useState<string[]>([]);
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Start with the first book you can record in, and yourself as the investor.
  useEffect(() => {
    if (!bookId && known && writable[0]) setBookId((writable.find((b) => forPerson && b.person === forPerson) || writable[0]).id);
  }, [bookId, writable, known, forPerson]);
  useEffect(() => {
    if (me && !investors.length) setInvestors([me]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me]);

  const chosen = writable.find((b) => b.id === bookId);
  const personal = Boolean(chosen?.personal);
  const accounts = (book.data?.accounts || []).filter((a) => a.status === "active");
  const people = (members.data || []).filter((m) => !m.is_deceased).map((m) => ({ username: m.person_id, name: m.display_name }));
  const nameOf = (id: string) => people.find((p) => p.username === id)?.name || "Someone";
  const suggestions = useMemo(() => {
    const q = platform.trim().toLowerCase();
    return q.length < 1 ? [] : (platforms.data || []).filter((p) => p.toLowerCase().includes(q) && p.toLowerCase() !== q).slice(0, 4);
  }, [platform, platforms.data]);

  async function submit() {
    const problem = checkNew({ name, platform, amount, investedOn, access, maturityOn, firstPayoutOn, lockInUntil, returnKind, returnValue, kind, kindOther,
      investors: personal ? ["me"] : investors });
    if (!bookId) return setError("Choose the book it belongs to.");
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      // Same payload as the console's "Add an investment".
      let into = bookId;
      if (into.startsWith(NEW)) {
        const person = into.slice(NEW.length);
        const kid = (wards.data || []).find((w) => w.child.id === person);
        const set = await call<{ id: string }>("/finance/entities/", { method: "POST",
          body: JSON.stringify({ name: kid ? `${kid.child.name}'s money` : "My money", entity_type: "person", ...(kid ? { for_person_id: person } : {}) }) });
        into = set.id;
        // Kept, so trying again after a problem doesn't set up a second one.
        await books.reload();
        setBookId(into);
      }
      const made = await call<{ id: string }>(`/finance/entities/${into}/investments/`, {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(), kind, kind_other: kindOther.trim(), platform: platform.trim(), amount: amount.trim(), invested_on: investedOn,
          paid_from_id: paidFrom, return_kind: returnKind, return_value: returnKind === "not_agreed" ? "" : returnValue.trim(), access,
          maturity_on: access === "maturity" ? maturityOn : "", first_payout_on: access === "payouts" ? firstPayoutOn : "",
          payout_frequency: access === "payouts" ? frequency : "", payout_amount: access === "payouts" ? payoutAmount.trim() : "",
          lock_in_until: access === "lock_in" ? lockInUntil : "",
          investors: personal ? [] : investors.map((person_id) => ({ person_id })),
        }),
      });
      toast("Investment added");
      router.replace({ pathname: "/investment/[id]", params: { id: made.id } });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const today = toDateParam(new Date());
  return (
    <Screen back bell={false} title="Add an investment" lead={personal ? "Private to this book." : "Only this book and the people you tag can see it."}>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      <SectionHead title="What it is" />
      {writable.length > 1 ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Whose money</Meta>
          <Chips label="Whose money" value={bookId} onChange={(v) => { setBookId(v); setPaidFrom(""); }} options={writable.map((b) => ({ id: b.id, label: b.label }))} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <Meta style={{ marginBottom: 2 }}>Kind</Meta>
      <Chips label="Kind" value={kind} onChange={setKind} options={[...KINDS]} />
      <View style={{ height: 12 }} />
      {kind === "other" ? <TextField label="What kind of investment?" value={kindOther} onChangeText={setKindOther} /> : null}
      <TextField label="Name" value={name} onChangeText={setName} placeholder="For example, Kofi's cold store" autoCapitalize="sentences" />
      <TextField label="Where the money went" value={platform} onChangeText={setPlatform} placeholder="A bank, platform, business or person" hint="Databank, Binance, Fidelity Bank, Kofi Mensah..." />
      {suggestions.length ? (
        <View style={{ marginTop: -6, marginBottom: 12 }}>
          <Chips sections label="Used before" value="" onChange={(v) => setPlatform(v)} options={suggestions.map((p) => ({ id: p, label: p }))} />
        </View>
      ) : null}

      <SectionHead title="Money in" />
      <TextField label={`Amount invested${book.data ? ` (${book.data.primary_currency})` : ""}`} value={amount} onChangeText={setAmount} keyboardType="decimal-pad" placeholder="0.00" />
      <DateField label="Date invested" value={investedOn} onChange={setInvestedOn} max={today} />
      <Meta style={{ marginBottom: 2 }}>Paid from</Meta>
      <Chips label="Paid from" value={paidFrom} onChange={setPaidFrom} options={[{ id: "", label: "Outside the books" }, ...accounts.map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))]} />

      {!personal ? (
        <Appear key={bookId}>
          <SectionHead title="Who invested" action={{ label: "Add", onPress: () => setPicking(true) }} />
          <Rows>
            {investors.map((id) => (
              <Row key={id} icon={UserMinus} title={nameOf(id)} meta={id === me ? "You" : "Tap to remove"} onPress={() => setInvestors((x) => x.filter((y) => y !== id))} />
            ))}
            {!investors.length ? <Row icon={UserPlus} title="Tag who invested" onPress={() => setPicking(true)} /> : null}
          </Rows>
        </Appear>
      ) : null}

      <SectionHead title="Expected return" />
      <Chips label="Expected return" value={returnKind} onChange={setReturnKind} options={[...RETURNS]} />
      {returnKind !== "not_agreed" ? (
        <View style={{ marginTop: 12 }}>
          <TextField label={returnKind === "amount" ? "Expected profit" : "Percentage"} value={returnValue} onChangeText={setReturnValue} keyboardType="decimal-pad"
            placeholder={returnKind === "amount" ? "0.00" : "e.g. 26"} />
        </View>
      ) : null}

      <SectionHead title="When the money can be taken" />
      <Chips label="When the money can be taken" value={access} onChange={setAccess} options={[...ACCESS]} />
      <View style={{ marginTop: 12 }}>
        {access === "maturity" ? <DateField label="Maturity date" value={maturityOn} onChange={setMaturityOn} min={investedOn} /> : null}
        {access === "payouts" ? (
          <>
            <DateField label="First payout" value={firstPayoutOn} onChange={setFirstPayoutOn} min={investedOn} />
            <Chips label="How often" value={frequency} onChange={setFrequency} options={[...FREQUENCIES]} />
            <View style={{ height: 12 }} />
            <TextField label="Each payout, about (optional)" value={payoutAmount} onChangeText={setPayoutAmount} keyboardType="decimal-pad" placeholder="0.00" />
          </>
        ) : null}
        {access === "lock_in" ? <DateField label="Locked in until" value={lockInUntil} onChange={setLockInUntil} min={investedOn} /> : null}
      </View>
      <Card style={{ marginTop: 4, padding: 12 }}>
        <Meta>You'll be told a week before, and on the day.</Meta>
      </Card>

      <View style={{ marginTop: 24 }}>
        <PrimaryButton label="Add investment" onPress={submit} busy={busy} disabled={!writable.length} />
      </View>
      <PersonSheet open={picking} title="Who invested" people={people.filter((p) => !investors.includes(p.username))} onPick={(id) => { if (id) setInvestors((x) => [...x, id]); }} onClose={() => setPicking(false)} />
    </Screen>
  );
}
