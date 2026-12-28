import { useState } from "react";
import { Landmark, Plus } from "lucide-react-native";
import { useLocalSearchParams } from "expo-router";
import { DebtRows, DebtTotals } from "@/design/FamilyDebt";
import { DebtSheet } from "@/design/FamilyDebtDetail";
import { AddDebtSheet, type Lender } from "@/design/FamilyDebtSheets";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { Empty, ErrorNote, Screen, SectionHead, Skeleton } from "@/design/ui";
import { useRefocus } from "@/lib/useRefocus";
import { useApi } from "@/lib/useApi";
import { View } from "react-native";
import type { DebtOverview } from "@/lib/familyDebt";

type Member = { person_id?: string; display_name: string; is_deceased?: boolean };

/**
 * Family debt: money the family has borrowed. One page for every debt of the books you may see: the total still owed
 * per currency, each debt with how far it is repaid, and the paid-off ones apart. Opened from Finance, or from a notice (?id=).
 */
export default function FamilyDebtScreen() {
  const params = useLocalSearchParams<{ id?: string }>();
  const debts = useApi<DebtOverview>("/finance/family-debt/");
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState<string | null>(typeof params.id === "string" ? params.id : null);
  const people = useApi<Member[]>(adding || openId ? "/families/members/?with_generation=false" : null);
  const hidden = useHiddenAmounts();
  useRefocus(() => void debts.reload());
  const members: Lender[] = (people.data || []).filter((m) => m.person_id && !m.is_deceased).map((m) => ({ id: m.person_id as string, label: m.display_name }));
  const data = debts.data;
  const funds = data?.funds || [];
  return (
    <Screen back title="Family debt" lead="Money the family has borrowed."
      header={<View style={{ flexDirection: "row", justifyContent: "flex-end" }}><EyeButton shown={hidden.shown} onToggle={hidden.toggle} /></View>}
      action={funds.length ? { icon: Plus, label: "Add a debt", onPress: () => setAdding(true) } : undefined}
      onRefresh={debts.refresh} refreshing={debts.refreshing}>
      {debts.loading && !data ? <Skeleton rows={3} /> : debts.error && !data ? <ErrorNote message={debts.error} onRetry={debts.refresh} /> : data ? (
        <>
          <DebtTotals totals={data.totals} mask={hidden.mask} />
          <SectionHead title="Still owed" aside={data.open.length || undefined} action={funds.length ? { label: "Add", onPress: () => setAdding(true) } : undefined} />
          {data.open.length ? <DebtRows rows={data.open} mask={hidden.mask} onOpen={(d) => setOpenId(d.id)} /> : (
            <Empty icon={Landmark}>{funds.length ? "The family owes nothing. Add a debt when it borrows." : "The family owes nothing in the books you can see."}</Empty>
          )}
          {data.paid.length ? (
            <>
              <SectionHead title="Paid off" aside={data.paid.length} />
              <DebtRows rows={data.paid} mask={hidden.mask} onOpen={(d) => setOpenId(d.id)} />
            </>
          ) : null}
        </>
      ) : null}
      <AddDebtSheet open={adding} funds={funds} members={members} onClose={() => setAdding(false)} onDone={(id) => { void debts.reload(); setOpenId(id); }} />
      <DebtSheet id={openId} members={members} mask={hidden.mask} onClose={() => setOpenId(null)} onChanged={() => void debts.reload()} />
    </Screen>
  );
}
