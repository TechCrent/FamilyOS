import { useEffect, useMemo, useState } from "react";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { UserMinus, UserPlus } from "lucide-react-native";
import { Card, Chips, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, TextField, useToast } from "@/design/ui";
import { PersonSheet } from "@/design/forms";
import { Appear } from "@/design/Motion";
import { DateField } from "@/design/DateField";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { formatDate, toDateParam } from "@/lib/format";
import type { Account, Entity } from "@/lib/finance";
import { places } from "@/lib/accounts";
import { ChargeLine, useCharge } from "@/design/ChargeLine";
import { MoneyField } from "@/design/MoneyField";
import { InvestorParts } from "@/design/InvestorParts";
import { money } from "@/lib/finance";
import { ACCESS, BILL_TERMS, FREQUENCIES, KINDS, RETURNS, addDays, addMonths, billFigures, bondFigures, checkNew, firstCouponDate, partsPayload, partsProblem, workingLine, type PartsMode } from "@/lib/investments";
import type { FamilyOverview, Member } from "@/lib/people";
import { HOME_CURRENCY } from "@/lib/choices";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Ward = { child: { id: string; name: string }; looks_after?: boolean };
type Choice = { id: string; label: string; personal: boolean; person?: string };
function addMonthsTo(date: string, months: number) { return addMonths(date, months); }
/** Someone's own book that doesn't exist yet: it's set up when the investment is saved. */
const NEW = "new:";

type Book = Entity & { accounts: Account[] };

/**
 * Add an investment: what it is, where the money went,
 * when and how much, who invested, the expected return and when the money can be taken.
 * Kept short: coins, documents and the rest can be added later from the console or the investment.
 */
export default function NewInvestmentScreen() {
  const { call } = useSession();
  const { colors } = useTheme();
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
  // Treasury bills, bonds and deposits (the same rules as the server, for the live result).
  const [startOn, setStartOn] = useState("");
  const [term, setTerm] = useState<string>("182");
  const [termOther, setTermOther] = useState("");
  const [maturityEdit, setMaturityEdit] = useState<string | null>(null);
  const [totalEdit, setTotalEdit] = useState<string | null>(null);
  const [faceValue, setFaceValue] = useState("");
  const [couponEvery, setCouponEvery] = useState<string>("half_yearly");
  const [depositEvery, setDepositEvery] = useState<string>("once"); // a deposit: when its interest is paid
  const [firstEdit, setFirstEdit] = useState<string | null>(null);
  const [partsMode, setPartsMode] = useState<PartsMode>("percent");
  const [parts, setParts] = useState<Record<string, string>>({});
  const [rollKind, setRollKind] = useState<string>("none");
  const [rollFor, setRollFor] = useState<string>("times");
  const [rollTimes, setRollTimes] = useState("1");
  const [rollUntil, setRollUntil] = useState("");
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

  const isDeposit = kind === "fixed_deposit";
  const isBond = kind === "bond";
  const pays = isBond || (isDeposit && depositEvery !== "once"); // interest paid as it goes, worked out like a bond's
  const every = isBond ? couponEvery : depositEvery;
  const isBill = (kind === "tbill" || isDeposit) && !pays; // interest comes with the money at maturity
  const timed = isBill || pays;
  const cur = book.data?.primary_currency || HOME_CURRENCY;
  const begins = startOn || investedOn;
  const termDays = term === "other" ? Number(termOther) : Number(term);
  const maturityAuto = (isBill || pays) && !isBond && termDays > 0 ? addDays(begins, termDays) : "";
  const maturity = maturityEdit ?? maturityAuto;
  const rate = Number(returnValue);
  const bill = isBill && maturity && returnValue ? billFigures(Number(amount), rate, begins, maturity) : null;
  const bond = pays && maturity && returnValue
    ? bondFigures(Number(isBond ? faceValue || amount : amount), isBond && amount ? Number(amount) : null, rate, every, begins, firstEdit, maturity) : null;
  const shownTotal = totalEdit ?? (bill ? bill.maturityAmount.toFixed(2) : "");
  const firstCoupon = firstEdit ?? (pays && maturity ? firstCouponDate(begins, every, maturity) || "" : "");
  const show = (n: number | string) => money(String(n), cur);
  const partValues = investors.map((id) => parts[id] ?? "");
  const chosen = writable.find((b) => b.id === bookId);
  const personal = Boolean(chosen?.personal);
  // Places that hold money: a multi-account is offered by its places, never itself.
  const accounts = places(book.data?.accounts || []);
  const charge = useCharge({ accountId: paidFrom, amount: isBond ? amount || faceValue : amount, currency: cur });
  const people = (members.data || []).filter((m) => !m.is_deceased).map((m) => ({ username: m.person_id, name: m.display_name }));
  const nameOf = (id: string) => people.find((p) => p.username === id)?.name || "Someone";
  const suggestions = useMemo(() => {
    const q = platform.trim().toLowerCase();
    return q.length < 1 ? [] : (platforms.data || []).filter((p) => p.toLowerCase().includes(q) && p.toLowerCase() !== q).slice(0, 4);
  }, [platform, platforms.data]);

  async function submit() {
    const paid = isBond ? amount || faceValue : amount;
    const problem = checkNew({ name, platform, amount: paid, investedOn, access: timed ? "none" : access,
      maturityOn: timed ? maturity : maturityOn, firstPayoutOn, lockInUntil, returnKind: timed ? "percent_year" : returnKind, returnValue, kind, kindOther,
      investors: personal ? ["me"] : investors, startOn, faceValue }) || (isBond && !faceValue.trim() ? "Write the face value." : null)
      || (timed && !maturity ? (isBill ? "Choose the term, or give the maturity date." : "Give the maturity date.") : null)
      || (rollKind !== "none" && rollFor === "times" && !/^[1-9]\d?$/.test(rollTimes) ? "Say how many times it rolls over." : null)
      || (rollKind !== "none" && rollFor === "until" && !rollUntil ? "Say the date the roll-over runs until." : null);
    if (!bookId) return setError("Choose the book it belongs to.");
    if (problem) return setError(problem);
    const partsIssue = !personal && investors.length > 1 ? partsProblem(partsMode, partValues, Number(isBond ? amount || faceValue : amount)) : null;
    if (partsIssue) return setError(partsIssue);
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
      const fee = paidFrom ? await charge.ready() : {};
      const made = await call<{ id: string }>(`/finance/entities/${into}/investments/`, {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(), kind, kind_other: kindOther.trim(), platform: platform.trim(), amount: (isBond ? amount || faceValue : amount).trim(),
          invested_on: investedOn, paid_from_id: paidFrom, ...fee, lock_in_until: !timed && access === "lock_in" ? lockInUntil : "",
          ...(timed ? {
            // Bills, bonds and deposits: the server works out what is left blank, the same way as the live result.
            return_kind: "percent_year", return_value: returnValue.trim(), start_on: startOn, maturity_on: maturity,
            ...(!isBond && maturityEdit === null && termDays > 0 ? { term_days: termDays } : {}),
            ...(isBill ? { access: "maturity", payout_frequency: "", ...(totalEdit !== null ? { expected_total: totalEdit } : {}) } : {}),
            ...(pays ? { payout_frequency: every, ...(firstEdit ? { first_payout_on: firstEdit } : {}) } : {}),
            ...(isBond ? { face_value: faceValue.trim() } : {}),
            ...(timed && rollKind !== "none" ? { rollover_kind: rollKind, rollover_for: rollFor, rollover_times: rollFor === "times" ? rollTimes : "",
              rollover_until: rollFor === "until" ? rollUntil : "" } : {}),
          } : {
            return_kind: returnKind, return_value: returnKind === "not_agreed" ? "" : returnValue.trim(), access,
            maturity_on: access === "maturity" ? maturityOn : "", first_payout_on: access === "payouts" ? firstPayoutOn : "",
            payout_frequency: access === "payouts" ? frequency : "", payout_amount: access === "payouts" ? payoutAmount.trim() : "",
          }),
          investors: personal ? [] : partValues.some((v) => v.trim()) ? partsPayload(investors, partsMode, partValues) : investors.map((person_id) => ({ person_id })),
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
      <Chips label="Kind" value={kind} onChange={(k) => { setKind(k); setMaturityEdit(null); setTotalEdit(null); setFirstEdit(null); }} options={[...KINDS]} />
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
      {isBond ? (
        <>
          <MoneyField label={`Face value (${cur})`} value={faceValue} onChangeText={setFaceValue} hint="What the bond pays back at maturity." />
          <MoneyField label={`Price paid, if not the face value (${cur})`} value={amount} onChangeText={(v) => { setAmount(v); setTotalEdit(null); }} />
        </>
      ) : <MoneyField label={`${isBill || isDeposit ? "Principal amount" : "Amount invested"} (${cur})`} value={amount} onChangeText={(v) => { setAmount(v); setTotalEdit(null); }} />}
      <DateField label={timed ? "Purchase date (when the money left)" : "Date invested"} value={investedOn} onChange={setInvestedOn} max={today} />
      {timed ? <DateField label="Start date (optional)" value={startOn} onChange={(v) => { setStartOn(v); setTotalEdit(null); setFirstEdit(null); }}
        hint="Leave blank if it starts on the purchase date." /> : null}
      <Meta style={{ marginBottom: 2 }}>Paid from</Meta>
      <Chips label="Paid from" value={paidFrom} onChange={setPaidFrom} options={[{ id: "", label: "Outside the books" }, ...accounts.map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))]} />
      <ChargeLine c={charge} />

      {!personal ? (
        <Appear key={bookId}>
          <SectionHead title="Who invested" action={{ label: "Add", onPress: () => setPicking(true) }} />
          <Rows>
            {investors.map((id) => (
              <Row key={id} icon={UserMinus} title={nameOf(id)} meta={id === me ? "You" : "Tap to remove"} onPress={() => setInvestors((x) => x.filter((y) => y !== id))} />
            ))}
            {!investors.length ? <Row icon={UserPlus} title="Tag who invested" onPress={() => setPicking(true)} /> : null}
          </Rows>
          {investors.length > 1 ? (
            <>
              <SectionHead title="Their parts" />
              <InvestorParts people={investors.map((id) => ({ id, name: nameOf(id) }))} mode={partsMode} values={partValues}
                onMode={setPartsMode} onValues={(v) => setParts(Object.fromEntries(investors.map((id, i) => [id, v[i]])))}
                principal={Number(isBond ? amount || faceValue : amount) || 0} currency={cur} />
            </>
          ) : null}
        </Appear>
      ) : null}

      {timed ? (
        <>
          <SectionHead title={isBond ? "Interest and term" : "Term and interest"} />
          {isDeposit ? (
            <>
              <Meta style={{ marginBottom: 2 }}>Interest is paid</Meta>
              <Chips label="Interest is paid" value={depositEvery} onChange={(v) => { setDepositEvery(v); setFirstEdit(null); setTotalEdit(null); }}
                options={[{ id: "once", label: "At maturity" }, ...FREQUENCIES.filter((f) => f.id !== "once")]} />
              <View style={{ height: 12 }} />
            </>
          ) : null}
          {!isBond ? (
            <>
              <Meta style={{ marginBottom: 2 }}>Term</Meta>
              <Chips label="Term" value={term} onChange={(v) => { setTerm(v); setMaturityEdit(null); setTotalEdit(null); }}
                options={[...BILL_TERMS.map((t) => ({ id: String(t), label: `${t} days` })), { id: "other", label: "Other" }]} />
              <View style={{ height: 12 }} />
              {term === "other" ? <TextField label="Number of days" value={termOther} onChangeText={(v) => { setTermOther(v.replace(/\D/g, "")); setMaturityEdit(null); }} keyboardType="number-pad" placeholder="e.g. 90" /> : null}
            </>
          ) : null}
          <TextField label={isBond ? "Coupon (interest) rate, % a year" : "Interest rate, % a year"} value={returnValue} onChangeText={(v) => { setReturnValue(v.replace(/[^\d.]/g, "")); setTotalEdit(null); }}
            keyboardType="decimal-pad" placeholder="e.g. 7.5" />
          {isBond ? (
            <>
              <Meta style={{ marginBottom: 2 }}>Interest is paid</Meta>
              <Chips label="Interest is paid" value={couponEvery} onChange={(v) => { setCouponEvery(v); setFirstEdit(null); }} options={[...FREQUENCIES.filter((f) => f.id !== "once")]} />
              <View style={{ height: 12 }} />
              <Meta style={{ marginBottom: 2 }}>Term in years</Meta>
              <Chips label="Term in years" value="" onChange={(v) => { setMaturityEdit(addMonthsTo(begins, Number(v) * 12)); setFirstEdit(null); }}
                options={[2, 3, 5, 7, 10, 15, 20].map((y) => ({ id: String(y), label: `${y} years` }))} />
              <View style={{ height: 12 }} />
            </>
          ) : null}
          <DateField label="Maturity date" value={maturity} onChange={(v) => { setMaturityEdit(v); setTotalEdit(null); setFirstEdit(null); }} min={begins}
            hint={!isBond && maturityEdit === null ? "Worked out from the start date and term. You can change it." : undefined} />
          {pays ? <DateField label="First interest date" value={firstCoupon} onChange={setFirstEdit} min={begins} hint="Worked out from the start date. You can change it." /> : null}
          {isBill ? (
            <MoneyField label={`Maturity amount (${cur})`} value={shownTotal} onChangeText={setTotalEdit}
              hint="Worked out as you type. Change it to what the bank's paper says." />
          ) : null}
          {bill ? (
            <Card style={{ padding: 12, gap: 4 }}>
              <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>
                {`You get ${show(shownTotal || bill.maturityAmount)} on ${formatDate(maturity)}, of which ${show(Number(shownTotal || bill.maturityAmount) - Number(amount))} is interest`}
              </Text>
              <Meta>{workingLine(rate, bill.days, bill.interest, show)}</Meta>
            </Card>
          ) : null}
          {bond ? (
            <Card style={{ padding: 12, gap: 4 }}>
              <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>
                {`${bond.coupon !== null ? `${show(bond.coupon)} paid ${(FREQUENCIES.find((f) => f.id === every)?.label || "").toLowerCase()}, ${bond.payments} payments${bond.lastPayment !== null && bond.lastPayment !== bond.coupon ? `, the last ${show(bond.lastPayment)}` : ""}. ` : ""}Interest in total ${show(bond.totalInterest)}`}
              </Text>
              <Meta>{`Back at maturity ${show(bond.maturityAmount)} · Total back ${show(bond.totalBack)} · ${bond.gain >= 0 ? "Gain" : "Loss"} ${show(Math.abs(bond.gain))}`}</Meta>
            </Card>
          ) : null}
          {timed ? (
            <>
              <SectionHead title="At maturity" />
              <Meta style={{ marginBottom: 2 }}>Roll it over?</Meta>
              <Chips label="Roll it over" value={rollKind} onChange={setRollKind}
                options={[{ id: "none", label: "No" }, { id: "principal", label: "Principal only" }, { id: "principal_interest", label: "Principal and interest" }]} />
              {rollKind !== "none" ? (
                <View style={{ marginTop: 12 }}>
                  <Meta style={{ marginBottom: 2 }}>For how long</Meta>
                  <Chips label="For how long" value={rollFor} onChange={setRollFor}
                    options={[{ id: "times", label: "A number of times" }, { id: "until", label: "Until a date" }, { id: "open", label: "Until told otherwise" }]} />
                  <View style={{ height: 12 }} />
                  {rollFor === "times" ? <TextField label="How many times" value={rollTimes} onChangeText={(v) => setRollTimes(v.replace(/\D/g, ""))} keyboardType="number-pad" /> : null}
                  {rollFor === "until" ? <DateField label="Until" value={rollUntil} onChange={setRollUntil} min={maturity || begins} /> : null}
                  <Meta>The books don't change by themselves. You're reminded at maturity, because the rate usually changes.</Meta>
                </View>
              ) : null}
            </>
          ) : null}
          <Card style={{ marginTop: 12, padding: 12 }}>
            <Meta>You'll be told a week before, and on the day.</Meta>
          </Card>
        </>
      ) : null}

      {!timed ? (
        <>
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
        </>
      ) : null}

      <View style={{ marginTop: 24 }}>
        <PrimaryButton label="Add investment" onPress={submit} busy={busy} disabled={!writable.length} />
      </View>
      <PersonSheet open={picking} title="Who invested" people={people.filter((p) => !investors.includes(p.username))} onPick={(id) => { if (id) setInvestors((x) => [...x, id]); }} onClose={() => setPicking(false)} />
    </Screen>
  );
}
