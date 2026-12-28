import { useState } from "react";
import { Text, View } from "react-native";
import { router } from "expo-router";
import { Plus, Scale } from "lucide-react-native";
import { DebtAdd } from "@/design/DebtAdd";
import { DebtRow } from "@/design/DebtRows";
import { DebtSplit } from "@/design/DebtSplit";
import { MyLoans, type LoanRow } from "@/design/FamilyLoans";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Card, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, useToast } from "@/design/ui";
import { money } from "@/lib/finance";
import { inBucket, netWords, type DebtDetail, type DebtOverview, type DebtPeople } from "@/lib/debts";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

const CLOSED_SHOWN = 10;

/** Debts between people. Only the two people on a debt ever see it. */
export default function DebtsScreen() {
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const hidden = useHiddenAmounts();
  const view = useApi<DebtOverview>("/finance/people-debts/");
  const people = useApi<DebtPeople>("/finance/people-debts/people/");
  const fund = useApi<{ loans: LoanRow[] }>("/finance/me/");
  useRefocus(() => { void view.reload(); void fund.reload(); });
  const [adding, setAdding] = useState(false);
  const [splitting, setSplitting] = useState(false);
  const [allClosed, setAllClosed] = useState(false);
  const d = view.data;

  const open = (id: string) => router.push({ pathname: "/debt/[id]", params: { id } });
  const totals = (list: { currency: string; total: string }[], tone: "in" | "plain") => (
    list.length ? list.map((t) => (
      <Text key={t.currency} style={{ color: tone === "in" ? colors.success : colors.text, fontFamily: FONT.bold, fontSize: 20 }}>{hidden.mask(money(t.total, t.currency))}</Text>
    )) : <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 15 }}>Nothing</Text>
  );

  const needs = d ? inBucket(d.debts, "needs_me") : [];
  const openRows = d ? inBucket(d.debts, "open") : [];
  const waiting = d ? inBucket(d.debts, "waiting") : [];
  const closed = d ? inBucket(d.debts, "closed") : [];

  return (
    <Screen back title="Debts between people" lead="Only you and the other person can see a debt."
      action={{ icon: Plus, label: "Add a debt", onPress: () => setAdding(true) }}
      onRefresh={() => { void view.refresh(); void fund.reload(); }} refreshing={view.refreshing}>
      {view.loading ? <Skeleton rows={3} /> : view.error ? <ErrorNote message={view.error} onRetry={view.refresh} /> : d && !d.allowed ? (
        <Empty icon={Scale}>Debts between people are for family members aged 18 and over.</Empty>
      ) : d ? (
        <>
          <Card>
            <View style={{ padding: 16, gap: 14 }}>
              <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                <Meta>Owed to me</Meta>
                <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />
              </View>
              <View style={{ gap: 2 }}>{totals(d.owed, "in")}</View>
              <Meta>I owe</Meta>
              <View style={{ gap: 2 }}>{totals(d.owe, "plain")}</View>
            </View>
          </Card>
          <View style={{ flexDirection: "row", gap: 10, marginTop: 12 }}>
            <View style={{ flex: 1 }}><PrimaryButton label="Add a debt" onPress={() => setAdding(true)} /></View>
            <View style={{ flex: 1 }}><SecondaryButton label="Split a cost" onPress={() => setSplitting(true)} /></View>
          </View>

          {needs.length ? (
            <>
              <SectionHead title="Waiting for you" aside={needs.length} />
              <Rows>{needs.map((x) => <DebtRow key={x.id} debt={x} mask={hidden.mask} onPress={() => open(x.id)} />)}</Rows>
            </>
          ) : null}

          {d.people.length ? (
            <>
              <SectionHead title="Person by person" />
              <Rows>
                {d.people.map((p) => (
                  <Row key={p.person} title={p.name} arrow={false}
                    meta={p.net.map((n) => `${netWords(n.amount) === "owed" ? "owes you" : "you owe"} ${hidden.mask(money(String(Math.abs(Number(n.amount))), n.currency))}`).join(" · ")} />
                ))}
              </Rows>
            </>
          ) : null}

          <SectionHead title="Open" aside={openRows.length} />
          {openRows.length ? <Rows>{openRows.map((x) => <DebtRow key={x.id} debt={x} mask={hidden.mask} onPress={() => open(x.id)} />)}</Rows>
            : <Empty icon={Scale}>No open debts.</Empty>}

          {waiting.length ? (
            <>
              <SectionHead title="Not agreed yet" aside={waiting.length} />
              <Rows>{waiting.map((x) => <DebtRow key={x.id} debt={x} mask={hidden.mask} onPress={() => open(x.id)} />)}</Rows>
            </>
          ) : null}

          {closed.length ? (
            <>
              <SectionHead title="Paid back or closed" aside={closed.length} />
              <Rows>{(allClosed ? closed : closed.slice(0, CLOSED_SHOWN)).map((x) => <DebtRow key={x.id} debt={x} mask={hidden.mask} onPress={() => open(x.id)} />)}</Rows>
              {!allClosed && closed.length > CLOSED_SHOWN ? <SecondaryButton label={`Show all ${closed.length}`} onPress={() => setAllClosed(true)} /> : null}
            </>
          ) : null}

          {fund.data?.loans?.length ? (
            <>
              <SectionHead title="From a fund" aside={fund.data.loans.length} />
              <MyLoans loans={fund.data.loans} onChanged={() => void fund.reload()} mask={hidden.mask} />
            </>
          ) : null}
        </>
      ) : null}

      <DebtAdd open={adding} people={people.data?.people || []} onClose={() => setAdding(false)}
        onAdd={async (body) => {
          const made = await call<DebtDetail>("/finance/people-debts/", { method: "POST", body: JSON.stringify(body) });
          toast(made.status === "waiting" ? "Added. They are asked to agree." : "Added");
          void view.reload();
        }} />
      <DebtSplit open={splitting} me={people.data?.me ?? null} people={people.data?.people || []} onClose={() => setSplitting(false)}
        onSplit={async (body) => {
          await call("/finance/people-debts/split/", { method: "POST", body: JSON.stringify(body) });
          toast("Split. Each person is asked to agree.");
          void view.reload();
        }} />
    </Screen>
  );
}
