import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { Eye, EyeOff, Landmark, Sprout, Wallet } from "lucide-react-native";
import { Meta, Row, Rows, Sheet, useToast } from "./ui";
import { router } from "expo-router";
import { FormSheet, ReasonSheet } from "./forms";
import { Appear } from "./Motion";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";

type Fund = { id: string; name: string; sees_amounts: boolean; grant_id: string | null };
type ChildMoney = {
  child: { id: string; name: string };
  has_account?: boolean;
  /** You look after this child's own money. */
  looks_after?: boolean;
  can_manage: boolean;
  all_funds: { grant_id: string; ends_on: string | null } | null;
  funds: Fund[];
};

/**
 * Children's money (finance plan, Part A): on a child's profile, for their parent or guardian (or the
 * family manager), a Money row saying what amounts the child can see before 18, and switches to
 * allow or stop it per fund or for every fund. Each change needs a reason; the child and their
 * guardians are told. Shows nothing to anyone else.
 */
export function ChildMoneyRow({ personId }: { personId: string }) {
  const { call } = useSession();
  const toast = useToast();
  const [data, setData] = useState<ChildMoney | null>(null);
  const [open, setOpen] = useState(false);
  const [allowing, setAllowing] = useState<{ fundId: string | null; label: string } | null>(null);
  const [stopping, setStopping] = useState<{ grantId: string; label: string } | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await call<ChildMoney>(`/finance/children/${personId}/access/`));
    } catch {
      setData(null); // not a child, or not yours to manage: nothing shows
    }
  }, [call, personId]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!data?.can_manage && !data?.looks_after) return null;
  const first = data.child.name.split(" ")[0];
  const shown = data.funds.filter((f) => f.sees_amounts).length;
  const summary = data.all_funds ? "Can see amounts in every fund" : shown ? `Can see amounts in ${shown} fund${shown === 1 ? "" : "s"}` : "Amounts hidden until 18";

  return (
    <>
      <View style={{ marginTop: 14 }}>
        {data.can_manage ? <Rows>
          <Row icon={Wallet} title="Money" meta={summary} onPress={() => setOpen(true)}
            accessibilityLabel={`Money. ${summary}. Tap to change what ${first} can see.`} />
        </Rows> : null}
        {data.looks_after ? (
          <Appear index={1} style={{ marginTop: 10 }}>
            <Rows>
              <Row icon={Sprout} title={`Invest for ${first}`} meta="You look after their money"
                onPress={() => router.push({ pathname: "/investment/new", params: { person: personId } })} />
            </Rows>
          </Appear>
        ) : null}
      </View>
      <Sheet open={open} title={`What ${first} can see`} onClose={() => setOpen(false)}>
        <Meta style={{ marginBottom: 12 }}>
          Under 18, {first} sees that money moved but not how much. You can let them see the amounts in a fund before then. They
          can never manage a family fund. Their own money isn't affected.
        </Meta>
        <Rows>
          <Row icon={data.all_funds ? Eye : EyeOff} title="Every fund"
            meta={data.all_funds ? `Amounts shown${data.all_funds.ends_on ? ` until ${formatDate(data.all_funds.ends_on)}` : ""}` : "Amounts hidden"}
            onPress={() => (data.all_funds ? setStopping({ grantId: data.all_funds.grant_id, label: "every fund" }) : setAllowing({ fundId: null, label: "every fund" }))} />
          {data.funds.map((f) => (
            <Row key={f.id} icon={Landmark} title={f.name}
              meta={f.sees_amounts ? (f.grant_id ? "Amounts shown" : "Amounts shown, through Every fund") : "Amounts hidden"}
              onPress={f.grant_id ? () => setStopping({ grantId: f.grant_id!, label: f.name }) : !f.sees_amounts ? () => setAllowing({ fundId: f.id, label: f.name }) : undefined} />
          ))}
        </Rows>
        {!data.funds.length ? <Meta style={{ marginTop: 10 }}>{data.has_account === false ? `${first} isn't using the app yet.` : `${first} isn't linked to any fund yet.`}</Meta> : null}
      </Sheet>
      <FormSheet
        open={Boolean(allowing)}
        title="Show the amounts"
        intro={`In ${allowing?.label || ""}. ${first} and their guardians are told.`}
        fields={[
          { name: "reason", label: "Why", required: true, multiline: true },
          { name: "ends_on", label: "Until (optional)", date: true, hint: "Leave empty to keep it until they turn 18" },
        ]}
        submitLabel="Show the amounts"
        onClose={() => setAllowing(null)}
        onSubmit={async (v) => {
          if (!allowing) return;
          const next = await call<ChildMoney>(`/finance/children/${personId}/access/`, {
            method: "POST", body: JSON.stringify({ fund_id: allowing.fundId, reason: v.reason, ends_on: v.ends_on || null }),
          });
          setData(next);
          toast(`${first} can now see the amounts in ${allowing.label}`);
        }}
      />
      <ReasonSheet
        open={Boolean(stopping)}
        title="Hide the amounts"
        intro={`In ${stopping?.label || ""}. ${first} and their guardians are told.`}
        prompt="Why?"
        submitLabel="Hide them"
        destructive
        onClose={() => setStopping(null)}
        onSubmit={async (reason) => {
          if (!stopping) return;
          try {
            setData(await call<ChildMoney>(`/finance/children/access/${stopping.grantId}/?reason=${encodeURIComponent(reason)}`, { method: "DELETE" }));
            toast("Hidden again");
          } catch (err) {
            toast(errorText(err));
          }
        }}
      />
    </>
  );
}
