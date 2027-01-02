import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Banknote, Ellipsis, Files, LayoutList, Users, Wallet } from "lucide-react-native";
import { AreaBar, useAreaPage, type AreaPage } from "@/design/AreaBar";
import { Body, Card, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { RecordDocuments } from "@/design/RecordDocuments";
import { PlaceMore } from "@/design/PlaceActions";
import { Step } from "@/design/Trail";
import { MorePage, PlaceHeader, PlaceRequestPanel } from "@/design/PlaceParts";
import { ChooseBookSheet } from "@/design/DealBook";
import { PlaceBookActions } from "@/design/PlaceBookSetup";
import { ConfirmSheet, DisputeSheet, Figures, ProposeCloseSheet } from "@/design/DealClosing";
import { EditDealSheet, RunnerSheet } from "@/design/DealEdit";
import { AddMoneySheet, DealAmount, MoneyPage } from "@/design/DealMoney";
import { PartnersPage } from "@/design/DealPartners";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { ReasonSheet } from "@/design/forms";
import { errorText, loadError } from "@/lib/api";
import { amountText, cancelLabel, dealCan, dealPages, mainAction, MAIN_LABEL, moreActions, MORE_LABEL, SPLIT_CHOICES, type DealDetail, type DealMoreId, type DealPage } from "@/lib/deals";
import { formatDate, statusTone } from "@/lib/format";
import { useRecordNav } from "@/lib/navigation";
import { foldPages, openPage } from "@/lib/place";
import { useSession } from "@/lib/session";

const ICON = { overview: LayoutList, money: Wallet, partners: Users, documents: Files, more: Ellipsis } as const;
const LABEL: Record<DealPage, string> = { overview: "Overview", money: "Money", partners: "Partners", documents: "Documents", more: "More" };
type Sheet = "edit" | "money" | "close" | "confirm" | "dispute" | "runner" | "book" | "cancel" | "leave" | "copy" | "business" | "undo" | null;

/** One deal: at most four pages (Overview, Money, Partners, More), one main button, everything else under More. */
export default function DealScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Deal", id);
  const { call } = useSession();
  const toast = useToast();
  const [d, setD] = useState<DealDetail | null>(null);
  const eye = useHiddenAmounts();
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [sheet, setSheet] = useState<Sheet>(null);
  const [sub, setSub] = useState<DealPage | null>(null);
  const [section, setSection] = useAreaPage<DealPage>("deal", ["overview", "money", "partners", "documents", "more"]);

  const load = useCallback(async () => {
    try {
      setD(await call<DealDetail>(`/deals/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the deal"));
    }
  }, [call, id]);
  useEffect(() => { void load(); }, [load]);

  if (!d) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  const pages: AreaPage<DealPage>[] = dealPages(d).map((p) => ({ id: p, label: LABEL[p], icon: ICON[p] }));
  const MORE: AreaPage<DealPage> = { id: "more", label: "More", icon: Ellipsis };
  const { bar, rest } = foldPages(pages, MORE, 4, true);
  const { tab: onBar = "overview", page: current = "overview" } = openPage<DealPage>(section, sub, bar, rest);
  const main = mainAction(d);
  const run = (m: ReturnType<typeof mainAction>) => setSheet(m === "agree" ? null : m === "confirm" ? "confirm" : m === "choose_book" ? "book" : m === "propose_close" ? "close" : "money");
  const post = async (path: string, done: string) => {
    try {
      await call(`/deals/${d.id}/${path}/`, { method: "POST", body: "{}" });
      toast(done);
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  };
  const mainPress = () => (main === "agree" ? void post("agree", "You are a partner.") : run(main));
  const copy = async () => {
    const made = await call<DealDetail>(`/deals/${d.id}/copy/`, { method: "POST", body: "{}" });
    toast("A new deal is ready.");
    router.replace({ pathname: "/deal/[id]", params: { id: made.id } });
  };
  const toBusiness = async () => {
    const out = await call<{ business_id: string; business_name: string; needs_review: boolean }>(`/deals/${d.id}/to-business/`, { method: "POST", body: "{}" });
    toast(out.needs_review ? "It is a business now. It waits for review." : "It is a business now.");
    await load();
    if (out.business_id) router.push({ pathname: "/business/[id]", params: { id: out.business_id } });
  };
  const moreRun: Record<DealMoreId, () => void> = {
    edit: () => setSheet("edit"), propose_close: () => setSheet("close"), undo: () => setSheet("undo"), copy: () => setSheet("copy"), to_business: () => setSheet("business"),
    change_runner: () => setSheet("runner"), choose_book: () => setSheet("book"), cancel: () => setSheet("cancel"), leave: () => setSheet("leave"), dispute: () => setSheet("dispute"),
  };
  const closing = d.closing;
  const split = (s: string) => SPLIT_CHOICES.find((c) => c.id === s)?.label || s;

  return (
    <Screen name={d.name} back pin={nav} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} refreshing={refreshing}
      footer={<AreaBar pages={bar} value={onBar} onChange={(p) => { setSub(null); setSection(p); }} action={main ? { label: MAIN_LABEL[main], icon: Banknote, onPress: mainPress } : undefined} />}>
      <Title size={25}>{d.name}</Title>
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <StatusDot label={d.status_label} tone={statusTone(d.status)} />
        {d.business_id ? <StatusDot label="Now a business" tone="success" /> : null}
        {d.amounts_hidden ? null : <View style={{ marginLeft: "auto" }}><EyeButton shown={eye.shown} onToggle={eye.toggle} /></View>}
      </View>
      <Meta style={{ marginTop: 6 }}>{[d.holder_label, d.run_by_name ? `Run by ${d.run_by_name}` : null, d.ends_on ? `ends ${formatDate(d.ends_on)}` : null].filter(Boolean).join(" · ")}</Meta>
      <PlaceHeader x={d} />
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      <PlaceRequestPanel x={d} reload={load} />

      {current === "overview" ? (
        <View style={{ marginTop: 16, gap: 16 }}>
          {d.what ? <Body>{d.what}</Body> : null}
          {d.status === "closing" || d.status === "closed" ? (
            <Card style={{ padding: 16, gap: 10 }}>
              <SectionHead title={d.status === "closed" ? "How it closed" : "Closing the deal"} />
              {closing?.figures ? <Figures figures={closing.figures} currency={d.currency} mask={eye} /> : <Body tone="secondary">The figures are hidden from you.</Body>}
              {closing?.waiting_for?.length ? <Meta>{`Waiting for ${closing.waiting_for.join(", ")}.`}</Meta> : null}
              {closing?.approved_by ? <Meta>{`Approved by ${closing.approved_by}.`}</Meta> : d.status === "closing" && d.ownership === "family" && !closing?.posted ? <Meta>An adult who isn't a partner approves the figures.</Meta> : null}
              {closing?.payouts?.length ? closing.payouts.map((p) => {
                const who = d.partners.find((x) => x.id === p.partner_id)?.name || "A partner";
                return <Meta key={p.partner_id}>{`${who}: owed ${eye.mask(amountText(p.owed, d.currency))}, paid ${eye.mask(amountText(p.paid, d.currency))}.`}</Meta>;
              }) : null}
              {d.status === "closing" && dealCan(d, "confirm") ? <PrimaryButton label="Confirm the figures" onPress={() => setSheet("confirm")} /> : null}
              {d.status === "closing" && dealCan(d, "dispute") ? <SecondaryButton label="Something is wrong" onPress={() => setSheet("dispute")} /> : null}
            </Card>
          ) : null}
          {d.disputes?.length ? (
            <View style={{ gap: 4 }}>{d.disputes.map((x, i) => <Body key={i} tone="secondary">{`${x.partner} says: ${x.note}`}</Body>)}</View>
          ) : null}
          <Facts items={[
            ["Money put in", d.amounts_hidden ? "Hidden" : eye.mask(amountText(d.put_in_total, d.currency))],
            ["Money back", d.amounts_hidden ? "Hidden" : <DealAmount key="back" value={d.money_back} currency={d.currency} eye={eye} />],
            ["Expected return", d.amounts_hidden || !d.expected_return ? null : eye.mask(amountText(d.expected_return, d.currency))],
            ["Starts", d.starts_on ? formatDate(d.starts_on) : null], ["Ends", d.ends_on ? formatDate(d.ends_on) : null],
            ["Profit shared", d.partners.length ? split(d.profit_split) : null], ["A loss shared", d.partners.length ? split(d.loss_split) : null],
            ["Owner", d.owner_name || null],
          ]} />
          {d.waiting_moves?.length ? <Meta>{`${d.waiting_moves.length} money ${d.waiting_moves.length === 1 ? "record waits" : "records wait"} for the account's keeper to confirm.`}</Meta> : null}
        </View>
      ) : null}

      {current === "money" || (current === "overview" && !dealPages(d).includes("money")) ? (
        <PlaceBookActions kind="deal" id={d.id} name={d.name} currency={d.currency} isPrivate={d.ownership === "private"} canRecord={dealCan(d, "add_money")} hasBook={Boolean(d.book)} onDone={load} top={16} />
      ) : null}
      {current === "money" ? <View style={{ marginTop: 16 }}><MoneyPage d={d} eye={eye} reload={load} onAdd={() => setSheet("money")} /></View> : null}
      {current === "partners" ? <View style={{ marginTop: 16 }}><PartnersPage d={d} eye={eye} reload={load} /></View> : null}
      {current === "documents" ? <View style={{ marginTop: 16 }}><RecordDocuments recordType="Deal" recordId={d.id} /></View> : null}
      {current === "more" ? (
        <MorePage rest={rest} onOpen={setSub}>
          <View style={{ gap: 10 }}>
            {moreActions(d).map((a) => <SecondaryButton key={a} label={a === "cancel" ? cancelLabel(d) : MORE_LABEL[a]} danger={a === "cancel"} onPress={moreRun[a]} />)}
          </View>
          <PlaceMore x={d} thing="deal" id={d.id} name={d.name} reload={() => void load()} />
        </MorePage>
      ) : null}
      {onBar === "more" && current !== "more" ? <Step level={1} label={rest.find((r) => r.id === current)?.label || ""} close={() => { setSub(null); setSection("more"); }} /> : null}

      <EditDealSheet open={sheet === "edit"} d={d} onClose={() => setSheet(null)} onDone={load} />
      <AddMoneySheet open={sheet === "money"} d={d} start={main === "pay_share" ? "share_paid" : undefined} onClose={() => setSheet(null)} onDone={load} />
      <ProposeCloseSheet open={sheet === "close"} d={d} onClose={() => setSheet(null)} onDone={load} />
      <ConfirmSheet open={sheet === "confirm"} d={d} onClose={() => setSheet(null)} onDone={load} />
      <DisputeSheet open={sheet === "dispute"} d={d} onClose={() => setSheet(null)} onDone={load} />
      <RunnerSheet open={sheet === "runner"} d={d} onClose={() => setSheet(null)} onDone={load} />
      <ChooseBookSheet open={sheet === "book"} dealId={d.id} ownership={d.ownership} hasMoney={d.moves.length > 0} currency={d.currency} onClose={() => setSheet(null)} onDone={load} />
      <ReasonSheet open={sheet === "cancel"} title={`${cancelLabel(d)}?`} intro={d.status === "closing" ? "The figures are dropped and the deal goes back to open." : "Nothing is deleted. The deal stays in the list as cancelled."}
        submitLabel={cancelLabel(d)} destructive onClose={() => setSheet(null)} onSubmit={async () => { await call(`/deals/${d.id}/cancel/`, { method: "POST", body: "{}" }); toast("Done."); await load(); }} />
      <ReasonSheet open={sheet === "undo"} title="Undo the last money?" intro="Nothing is deleted. A new record cancels it, and both stay in the history." prompt="Why?" submitLabel="Undo it" destructive onClose={() => setSheet(null)}
        onSubmit={async (reason) => { await call(`/deals/${d.id}/undo/`, { method: "POST", body: JSON.stringify({ reason }) }); toast("Undone."); await load(); }} />
      <ReasonSheet open={sheet === "leave"} title="Not a partner?" intro="You are taken out of the deal, and it is no longer shown to you." submitLabel="Leave the deal" destructive
        onClose={() => setSheet(null)} onSubmit={async () => {
          await call(`/deals/${d.id}/leave/`, { method: "POST", body: "{}" });
          toast("You left the deal.");
          router.back();
        }} />
      <ReasonSheet open={sheet === "copy"} title="Do it again?" intro="Makes a new deal with the same partners and the same terms, and no money." submitLabel="Make a new deal"
        onClose={() => setSheet(null)} onSubmit={async () => { await copy(); }} />
      <ReasonSheet open={sheet === "business"} title="Turn it into a business?" intro="A business is registered with this name. The deal stays as its history." submitLabel="Register the business"
        onClose={() => setSheet(null)} onSubmit={async () => { await toBusiness(); }} />
    </Screen>
  );
}
