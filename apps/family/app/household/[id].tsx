import { AskAboutThis } from "@/design/AskAboutThis";
import { useCallback, useEffect, useMemo, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Car, ChefHat, ClipboardCheck, Gauge, Hammer, Package, Plus, Repeat, ScrollText, ShoppingCart, UserPlus, UserRound, Users } from "lucide-react-native";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { LocalPages } from "@/design/PagedList";
import { ActionSheet, Body, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Segmented, Sheet, Skeleton, TextField, Title, useToast, type SheetAction } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { FormSheet, PersonSheet, type FormField, type Person } from "@/design/forms";
import { PeopleSheet } from "@/design/PeopleSheet";
import { addEach } from "@/lib/addMany";
import { errorText, loadError } from "@/lib/api";
import { formatDate, labelFor, statusTone, toDateParam } from "@/lib/format";
import {
  checklistsToDo,
  dateProblem,
  DIETARY_KINDS,
  hasPower,
  OPEN_REPAIRS,
  quantityProblem,
  shoppingActions,
  standing,
  stockActions,
  visitNext,
  type Household,
  type Operations,
} from "@/lib/households";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";
import { useRefocus } from "@/lib/useRefocus";
import { HomeAsks } from "@/design/HomeAsks";
import { HouseholdTasks } from "@/design/HouseholdTasks";

type Section = "today" | "shopping" | "meals" | "repairs" | "visitors" | "people" | "upkeep";
// The area's pages, each made of the sections above.
const PAGES = ["today", "home", "upkeep", "people"] as const;
type Page = (typeof PAGES)[number];
const PAGE_SECTIONS: Record<Page, Section[]> = { today: ["today"], home: ["shopping", "meals"], upkeep: ["repairs", "upkeep"], people: ["people", "visitors"] };

type Form = { title: string; intro?: string; fields: FormField[]; submitLabel: string; destructive?: boolean; run: (v: Record<string, string>) => Promise<void> };
type Menu = { title: string; actions: SheetAction[] };
const OCCUPANCY = ["permanent_resident", "temporary_resident", "child_dependant", "relative", "spouse_partner", "domestic_employee", "caregiver", "live_in_staff", "guest", "other"];
type Pick = { title: string; allowNone?: string; onPick: (username: string | null) => void };

/** One household: its day-to-day running, with only the actions this person's powers allow (the server checks again). */
export default function HouseholdScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Household", id);
  const { call } = useSession();
  const toast = useToast();
  const { nameOf, me, members } = useMemberNames();
  const [hh, setHh] = useState<Household | null>(null);
  const [ops, setOps] = useState<Operations | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [page, setPage] = useAreaPage<Page>("household", PAGES);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [pick, setPick] = useState<Pick | null>(null);
  const [dietary, setDietary] = useState(false);
  const [addingPeople, setAddingPeople] = useState(false);
  const [livesAs, setLivesAs] = useState("permanent_resident");

  const base = `/households/${id}`;
  const load = useCallback(async () => {
    try {
      const [h, o] = await Promise.all([call<Household>(`${base}/`), call<Operations>(`${base}/operations/`)]);
      setHh(h);
      setOps(o);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the household"));
    }
  }, [call, base]);
  useEffect(() => {
    void load();
  }, [load]);
  // Coming back to the screen or the app reloads it, so a property linked from the console shows its actions.
  useRefocus(() => void load());

  /** Every write is one operations action; the server answers with the updated running of the house. */
  const post = useCallback(
    async (action: string, body: object, done?: string) => {
      const next = await call<Operations>(`${base}/operations/${action}/`, { method: "POST", body: JSON.stringify(body) });
      setOps(next);
      setError(null);
      if (done) toast(done);
    },
    [call, base, toast],
  );
  /** For one-tap actions: errors show on the screen instead of in a sheet. */
  const tap = (action: string, body: object, done: string) =>
    void post(action, body, done).catch((err) => setError(errorText(err)));

  const people: Person[] = useMemo(() => {
    const everyone = (members.data || []).filter((m) => m.username).map((m) => ({ username: m.username as string, name: m.display_name }));
    // Shoppers and drivers must live here; offer only them when the list of occupants is known.
    const living = new Set((hh?.members || []).filter((m) => !m.ended_on && m.username).map((m) => m.username as string));
    return living.size ? everyone.filter((p) => living.has(p.username)) : everyone;
  }, [members.data, hh?.members]);

  if (!hh || !ops) {
    return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;
  }

  const limited = ops.level === "limited";
  // One row per person: everyone living here now, then each one who left, once, with their latest departure.
  const occupants = (() => {
    const all = hh.members || [];
    const here = all.filter((m) => !m.ended_on);
    const hereIds = new Set(here.map((m) => m.person_id));
    const left = new Map<string, (typeof all)[number]>();
    for (const m of all) {
      if (!m.ended_on || hereIds.has(m.person_id)) continue;
      const seen = left.get(m.person_id);
      if (!seen || (seen.ended_on || "") < m.ended_on) left.set(m.person_id, m);
    }
    return [...here, ...left.values()];
  })();
  const can = (p: string) => hasPower(ops, p);
  const today = toDateParam(new Date());
  const todo = checklistsToDo(ops.cleaning_occurrences, me, ops);
  const missed = ops.occurrences.filter((o) => o.status === "missed");
  const shopping = ops.shopping.filter((s) => s.status !== "cancelled");

  // ---------------------------------------------------------------- forms

  function addToList() {
    setForm({
      title: "Add to the shopping list",
      intro: "A request isn't approved spending; someone else approves it.",
      submitLabel: "Add to list",
      fields: [
        { name: "name", label: "What's needed", required: true },
        { name: "quantity", label: "Quantity", initial: "1", keyboard: "decimal-pad", check: quantityProblem },
      ],
      run: (v) => post("shopping", { name: v.name, quantity: v.quantity || "1", unit: "each" }, "Added; it waits for approval."),
    });
  }

  function shoppingMenu(s: Operations["shopping"][number]) {
    const acts = shoppingActions(s, me, ops!);
    if (!acts.length) return undefined;
    return () =>
      setMenu({
        title: s.name,
        actions: [
          ...(acts.includes("approve")
            ? [{ label: "Approve", onPress: () => setPick({ title: "Who buys it?", allowNone: "Nobody named yet", onPick: (u) => tap("shopping-decide", { id: s.id, approve: true, shopper: u || "" }, "Approved.") }) }]
            : []),
          ...(acts.includes("bought")
            ? [{
                label: "Mark bought",
                onPress: () =>
                  setForm({
                    title: `Mark ${s.name} bought`,
                    submitLabel: "Mark bought",
                    fields: [{ name: "cost", label: "What did it cost?", hint: "Optional.", money: true }],
                    run: (v) => post("shopping-bought", { id: s.id, actual_cost: v.cost }, "Bought; stock updated."),
                  }),
              }]
            : []),
          ...(acts.includes("decline")
            ? [{
                label: "Decline",
                destructive: true,
                onPress: () =>
                  setForm({
                    title: `Decline ${s.name}`,
                    submitLabel: "Decline",
                    destructive: true,
                    fields: [{ name: "note", label: "Why decline?", required: true, multiline: true }],
                    run: (v) => post("shopping-decide", { id: s.id, approve: false, note: v.note }, "Declined."),
                  }),
              }]
            : []),
        ],
      });
  }

  function stockMenu(i: Operations["inventory"][number]) {
    const words = { use: ["Record use", `How much (${i.unit}) was used?`, "Use recorded."], add: ["Add stock", `How much (${i.unit}) was added?`, "Stock added."], count: ["Record a count", `Physical count (${i.unit})`, "Count recorded."] } as const;
    setMenu({
      title: i.name,
      actions: stockActions(i, ops!).map((kind) => ({
        label: words[kind][0],
        onPress: () =>
          setForm({
            title: `${words[kind][0]}: ${i.name}`,
            submitLabel: words[kind][0],
            fields: [{ name: "quantity", label: words[kind][1], required: true, keyboard: "decimal-pad", check: quantityProblem }],
            run: (v) => post("stock", { id: i.id, kind, quantity: v.quantity }, words[kind][2]),
          }),
      })),
    });
  }

  function reportRepair() {
    setForm({
      title: "Report a repair",
      submitLabel: "Report",
      fields: [
        { name: "description", label: "What's broken?", required: true, multiline: true },
        { name: "location", label: "Where?" },
      ],
      run: (v) => post("request", { description: v.description, location: v.location }, "Reported."),
    });
  }

  function repairMenu(r: Operations["requests"][number]) {
    const notFixed = r.can_say_not_fixed
      ? [{
          label: "It's not fixed",
          onPress: () =>
            setForm({
              title: "It's not fixed",
              submitLabel: "Tell them",
              fields: [{ name: "note", label: "What is still wrong?", multiline: true }],
              run: (v) => post("request-not-fixed", { id: r.id, note: v.note }, "They have been told."),
            }),
        }]
      : [];
    if (!(can("report_maintenance") && OPEN_REPAIRS.includes(r.status)) && !notFixed.length) return undefined;
    if (!(can("report_maintenance") && OPEN_REPAIRS.includes(r.status))) return () => setMenu({ title: r.description, actions: notFixed });
    return () =>
      setMenu({
        title: r.description,
        actions: [
          ...notFixed,
          {
            label: "Mark resolved",
            onPress: () =>
              setForm({
                title: "Mark the repair resolved",
                submitLabel: "Mark resolved",
                fields: [{ name: "note", label: "How was it fixed?", required: true, multiline: true }],
                run: (v) => post("request-status", { id: r.id, status: "resolved", note: v.note }, "Marked resolved."),
              }),
          },
          // Only once the household is linked to its property; otherwise it would be refused.
          ...(hh?.properties?.length ? [{
            label: "Pass to property management",
            hint: "Property management then holds the record.",
            onPress: () =>
              setForm({
                title: "Pass to property management",
                intro: "Property management then holds the record.",
                submitLabel: "Pass it on",
                fields: [{ name: "category", label: "Building category", initial: "general", hint: "For example general, plumbing, electrical, roofing or structural." }],
                run: (v) => post("request-escalate", { id: r.id, category: v.category || "general" }, "Passed to property management."),
              }),
          }] : []),
        ],
      });
  }

  function planVisit() {
    setForm({
      title: "Plan a visit",
      submitLabel: "Plan visit",
      fields: [
        { name: "guest", label: "Who is visiting?", required: true },
        { name: "arrives", label: "Arriving", initial: today, required: true, date: true, check: dateProblem },
        { name: "prep", label: "What should staff prepare?", multiline: true },
      ],
      run: (v) => post("visit", { guest_name: v.guest, arrives_on: v.arrives, staff_preparation: v.prep }, "Visit planned."),
    });
  }

  function recordReading(utilityId: string, kind: string) {
    setForm({
      title: `Record the ${labelFor(kind).toLowerCase()} reading`,
      submitLabel: "Record",
      fields: [
        { name: "value", label: "Reading", required: true, keyboard: "decimal-pad" },
        { name: "unit", label: "Unit", required: true, hint: "For example kWh." },
      ],
      run: (v) => post("reading", { id: utilityId, date: today, value: v.value, unit: v.unit }, "Reading recorded."),
    });
  }

  function logTrip(vehicle: Operations["vehicles"][number]) {
    setPick({
      title: "Who drove?",
      onPick: (driver) => {
        if (!driver) return;
        setForm({
          title: `Log a trip in ${vehicle.name}`,
          submitLabel: "Log trip",
          fields: [
            { name: "purpose", label: "What was the trip for?", required: true },
            { name: "note", label: "Private note", hint: "Optional. Only the keeper and administrators see it.", multiline: true },
          ],
          run: (v) => post("trip", { id: vehicle.id, when: today, purpose: v.purpose, driver, private_note: v.note }, "Trip logged."),
        });
      },
    });
  }

  // ---------------------------------------------------------------- sections

  // What the centre button offers: only what this person may do here.
  const canMembers = !limited && (hh.my_powers.includes("manage_membership") || hh.my_powers.includes("all"));
  const addActions: SheetAction[] = [
    ...(!limited ? [{ label: "Add a task", onPress: () => router.navigate({ pathname: "/tasks", params: { new: "1", household: hh.id } }) }] : []),
    ...(canMembers ? [{ label: "Add people who live here", onPress: () => setAddingPeople(true) }] : []),
    ...(!limited ? [{ label: "Add to the shopping list", onPress: addToList }] : []),
    { label: "Report a repair", onPress: reportRepair },
    ...(!limited ? [{ label: "Plan a visit", onPress: planVisit }] : []),
  ];

  const sections: Record<Section, JSX.Element> = {
    today: (
      <>
        <SectionHead title="To do" aside={todo.length || undefined} />
        {todo.length ? (
          <Rows>
            {todo.map((o) => (
              <Row
                key={o.id}
                icon={ClipboardCheck}
                title={o.name}
                meta={[`Due ${formatDate(o.due_on)}`, o.assignee && o.assignee !== me ? nameOf(o.assignee) : null, o.tasks.length ? o.tasks.join(", ") : null].filter(Boolean).join(" · ")}
                onPress={() => setMenu({ title: o.name, actions: [{ label: "Mark done", onPress: () => tap("checklist-done", { id: o.id }, "Marked done.") }] })}
              />
            ))}
          </Rows>
        ) : (
          <Empty icon={ClipboardCheck}>Nothing on your list.</Empty>
        )}

        <HouseholdTasks householdId={id} nameOf={nameOf} canAdd={!limited} />

        {limited && ops.readings_due.length ? (
          <>
            <SectionHead title="Readings due" />
            <Rows>
              {ops.readings_due.map((r) => (
                <Row key={r.id} icon={Gauge} title={`${labelFor(r.kind)} reading`} meta={r.due_on ? `Due ${formatDate(r.due_on)}` : null} onPress={() => recordReading(r.id, r.kind)} />
              ))}
            </Rows>
          </>
        ) : null}

        <SectionHead title={limited ? "My responsibilities" : "Routines"} />
        {ops.responsibilities.filter((r) => r.active).length ? (
          <Rows>
            {ops.responsibilities.filter((r) => r.active).map((r) => (
              <Row key={r.id} icon={Repeat} strong={false} title={r.name} meta={[labelFor(r.frequency), `next ${formatDate(r.next_due)}`, r.assignee ? nameOf(r.assignee) : null].filter(Boolean).join(" · ")} />
            ))}
          </Rows>
        ) : (
          <Empty>None.</Empty>
        )}
        {missed.length ? (
          <>
            <SectionHead title="Missed" aside={missed.length} />
            <Rows>
              {missed.map((o) => (
                <Row key={o.id} strong={false} title={o.name} meta={[`on ${formatDate(o.due_on)}`, o.reviewed_note || null].filter(Boolean).join(" · ")} metaDanger status={{ label: "Missed", tone: "danger" }} />
              ))}
            </Rows>
          </>
        ) : null}
        {ops.staff.length ? (
          <>
            <SectionHead title={limited ? "My arrangement" : "Staff"} />
            <Rows>
              {ops.staff.map((s) => (
                <Row key={s.id} icon={UserRound} title={s.name} meta={[labelFor(s.role), s.schedule || null, s.duties || null].filter(Boolean).join(" · ")} />
              ))}
            </Rows>
          </>
        ) : null}
      </>
    ),

    shopping: (
      <>
        <SectionHead title={limited ? "Shopping I'm asked to do" : "Shopping list"} aside={shopping.length || undefined} action={!limited ? { label: "Add", onPress: addToList } : undefined} />
        {shopping.length ? (
          <LocalPages keepScroll rows={shopping}>{(rows) => (
          <Rows>
            {rows.map((s) => (
              <Row
                key={s.id}
                icon={ShoppingCart}
                title={s.name}
                meta={[`${s.quantity} ${s.unit}`, s.requested_by ? `asked by ${nameOf(s.requested_by)}` : null, s.shopper ? `shopper ${nameOf(s.shopper)}` : null, s.automatic ? "low stock" : null].filter(Boolean).join(" · ")}
                status={{ label: labelFor(s.status), tone: statusTone(s.status) }}
                onPress={shoppingMenu(s)}
              />
            ))}
          </Rows>
          )}</LocalPages>
        ) : (
          <Empty icon={ShoppingCart}>Nothing to buy.</Empty>
        )}
        <SectionHead title="Supplies" aside={ops.inventory.length || undefined} />
        {ops.inventory.length ? (
          <LocalPages keepScroll rows={ops.inventory}>{(rows) => (
          <Rows>
            {rows.map((i) => (
              <Row
                key={i.id}
                icon={Package}
                title={i.name}
                meta={[`about ${i.quantity} ${i.unit}`, i.counted_quantity !== null ? `counted ${i.counted_quantity} on ${formatDate(i.counted_at || "")}` : "not counted yet", i.holding !== "shared" ? (i.mine ? "mine" : labelFor(i.holding)) : null].filter(Boolean).join(" · ")}
                status={i.low ? { label: "Low", tone: "danger" } : i.expired ? { label: "Expired", tone: "warning" } : null}
                onPress={() => stockMenu(i)}
              />
            ))}
          </Rows>
          )}</LocalPages>
        ) : (
          <Empty icon={Package}>No supplies listed.</Empty>
        )}
      </>
    ),

    meals: (
      <>
        <SectionHead title={limited ? "Meals I'm cooking" : "Meals"} />
        {ops.meals.length ? (
          <Rows>
            {ops.meals.map((m) => (
              <Row key={m.id} icon={ChefHat} title={m.dish} meta={[formatDate(m.date), labelFor(m.slot), m.alternatives ? `also ${m.alternatives}` : null, m.cook ? `cook ${nameOf(m.cook)}` : null].filter(Boolean).join(" · ")} />
            ))}
          </Rows>
        ) : (
          <Empty icon={ChefHat}>No meals planned.</Empty>
        )}
        <SectionHead title="Dietary notes" action={!limited && hh.my_membership ? { label: "Add mine", onPress: () => setDietary(true) } : undefined} />
        {ops.dietary_notes.length ? (
          <Rows>
            {ops.dietary_notes.map((n) => (
              <Row key={n.id} strong={false} title={`${n.person}: ${n.text}`} meta={labelFor(n.kind)} />
            ))}
          </Rows>
        ) : (
          <Empty>None you can see.</Empty>
        )}
      </>
    ),

    repairs: (
      <>
        <SectionHead title="Repairs" aside={ops.requests.length || undefined} action={{ label: "Report", onPress: reportRepair }} />
        {ops.requests.length ? (
          <LocalPages keepScroll rows={ops.requests}>{(rows) => (
          <Rows>
            {rows.map((r) => (
              <Row
                key={r.id}
                icon={Hammer}
                title={r.description}
                meta={[r.location || null, r.progress === "not_fixed" ? "reported as not fixed" : r.property_status ? `property management: ${labelFor(r.property_status)}` : null, r.resolution || null].filter(Boolean).join(" · ")}
                status={{ label: labelFor(r.status), tone: statusTone(r.status) }}
                onPress={repairMenu(r)}
              />
            ))}
          </Rows>
          )}</LocalPages>
        ) : (
          <Empty icon={Hammer}>No repairs reported.</Empty>
        )}
      </>
    ),

    visitors: (
      <>
        <SectionHead title={limited ? "Visitors to prepare for" : "Visitors"} aside={ops.visits.length || undefined} action={!limited ? { label: "Plan a visit", onPress: planVisit } : undefined} />
        {ops.visits.length ? (
          <LocalPages keepScroll rows={ops.visits}>{(rows) => (
          <Rows>
            {rows.map((v) => {
              const next = visitNext(v, me);
              return (
                <Row
                  key={v.id}
                  icon={Users}
                  title={v.guest_name}
                  meta={[`${formatDate(v.arrives_on)}${v.leaves_on ? ` to ${formatDate(v.leaves_on)}` : ""}`, v.host ? `host ${nameOf(v.host)}` : null, v.staff_preparation ? `prepare: ${v.staff_preparation}` : null].filter(Boolean).join(" · ")}
                  status={v.status ? { label: labelFor(v.status), tone: statusTone(v.status) } : null}
                  onPress={next ? () => setMenu({ title: v.guest_name, actions: [{ label: next === "arrived" ? "They've arrived" : "They've left", onPress: () => tap("visit-status", { id: v.id, status: next }, next === "arrived" ? "Marked arrived." : "Marked departed.") }] }) : undefined}
                />
              );
            })}
          </Rows>
          )}</LocalPages>
        ) : (
          <Empty icon={Users}>No visitors expected.</Empty>
        )}
      </>
    ),

    people: (
      <>
        <HomeAsks householdId={hh.id} canAsk={!!hh.can_ask} homes={hh.properties || []} onChanged={() => void load()} />
        {hh.members ? (
          <>
            <SectionHead title="Who lives here" aside={occupants.length || undefined} />
            {occupants.length || canMembers ? (
              <Rows>
                {canMembers ? <Row icon={UserPlus} title="Add people who live here" meta="Choose one or several" onPress={() => setAddingPeople(true)} /> : null}
                {occupants.map((m) => (
                  <Row key={m.id} icon={UserRound} title={m.name} meta={[labelFor(m.occupancy), m.ended_on ? `left ${formatDate(m.ended_on)}` : null].filter(Boolean).join(" · ")} status={m.status !== "active" ? { label: labelFor(m.status), tone: statusTone(m.status) } : null} />
                ))}
              </Rows>
            ) : (
              <Empty>No one recorded.</Empty>
            )}
          </>
        ) : null}
        {hh.roles && hh.roles.some((r) => !r.revoked_at) ? (
          <>
            <SectionHead title="Household roles" />
            <Rows>
              {hh.roles.filter((r) => !r.revoked_at).map((r) => (
                <Row key={r.id} strong={false} title={`${nameOf(r.username)}: ${r.title || labelFor(r.role)}`} meta={r.powers.map(labelFor).join(", ")} />
              ))}
            </Rows>
          </>
        ) : null}
        <SectionHead title="House rules" aside={hh.rules.length || undefined} />
        {hh.rules.length ? (
          <Rows>
            {hh.rules.map((r) => (
              <Row key={r.id} icon={ScrollText} strong={false} title={r.title} meta={[labelFor(r.category), r.text].join(" · ")} status={r.status !== "in_effect" ? { label: labelFor(r.status), tone: statusTone(r.status) } : null} />
            ))}
          </Rows>
        ) : (
          <Empty icon={ScrollText}>No rules recorded.</Empty>
        )}
      </>
    ),

    upkeep: (
      <>
        {!limited && ops.utilities.length ? (
          <>
            <SectionHead title="Meters" />
            <Rows>
              {ops.utilities.map((u) => {
                const last = u.readings[u.readings.length - 1];
                return (
                  <Row
                    key={u.id}
                    icon={Gauge}
                    title={`${labelFor(u.kind)} · ${u.provider}`}
                    meta={[u.next_reading_on ? `next reading ${formatDate(u.next_reading_on)}` : null, last ? `last ${last.value} ${last.unit}` : "no readings yet"].filter(Boolean).join(" · ")}
                    onPress={() => recordReading(u.id, u.kind)}
                  />
                );
              })}
            </Rows>
          </>
        ) : null}
        {ops.vehicles.length ? (
          <>
            <SectionHead title="Transport" />
            <Rows>
              {ops.vehicles.map((v) => (
                <Row key={v.id} icon={Car} title={v.name} meta={`${labelFor(v.kind)} · keeper ${nameOf(v.keeper)}`} onPress={can("organise_activities") ? () => logTrip(v) : undefined} />
              ))}
            </Rows>
            {ops.trips.length ? (
              <View style={{ marginTop: 12 }}>
                <Rows>
                  {ops.trips.slice(0, 10).map((t) => (
                    <Row key={t.id} strong={false} title={t.purpose} meta={[formatDate(t.when.slice(0, 10)), t.vehicle, t.driver ? nameOf(t.driver) : null, t.private_note || null].filter(Boolean).join(" · ")} />
                  ))}
                </Rows>
              </View>
            ) : null}
            <Meta style={{ marginTop: 8 }}>Typed by the household, not live tracking.</Meta>
          </>
        ) : null}
      </>
    ),
  };

  return (
    <Screen name={hh.name}
      pin={nav}
      back
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
      footer={
        <AreaBar
          value={page}
          onChange={setPage}
          pages={[
            { id: "today", label: "Today", icon: ClipboardCheck, badge: todo.length + missed.length || undefined },
            { id: "home", label: "Home", icon: ShoppingCart },
            { id: "upkeep", label: "Upkeep", icon: Hammer },
            { id: "people", label: "People", icon: Users },
          ]}
          action={addActions.length ? { label: "Add", icon: Plus, onPress: () => setAdding(true) } : undefined}
        />
      }
    >
      <Title size={25}>{hh.name}</Title>
      <AskAboutThis area="households" type="Household" id={String(hh.id)} />
      <Meta style={{ marginTop: 4 }}>{[labelFor(hh.category), hh.location || null, standing(hh)].filter(Boolean).join(" · ")}</Meta>
      {error ? (
        <View style={{ marginTop: 12 }}>
          <ErrorNote message={error} />
        </View>
      ) : null}
      {PAGE_SECTIONS[page].map((k) => <View key={k}>{sections[k]}</View>)}

      <FormSheet
        open={Boolean(form)}
        title={form?.title || ""}
        intro={form?.intro}
        fields={form?.fields || []}
        submitLabel={form?.submitLabel || ""}
        destructive={form?.destructive}
        onSubmit={async (v) => {
          await form?.run(v);
        }}
        onClose={() => setForm(null)}
      />
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      <ActionSheet open={adding} title="Add" actions={addActions} onClose={() => setAdding(false)} />
      <PersonSheet
        open={Boolean(pick)}
        title={pick?.title || ""}
        people={people}
        allowNone={pick?.allowNone}
        onPick={(u) => {
          const p = pick;
          setPick(null);
          // Let the picker slide away first, so a form that opens next gets the keyboard.
          setTimeout(() => p?.onPick(u), 320);
        }}
        onClose={() => setPick(null)}
      />
      <PeopleSheet
        open={addingPeople}
        title="Add people who live here"
        people={(members.data || []).filter((m) => m.person_id && !m.is_deceased).map((m) => ({ username: m.person_id as string, name: m.display_name, meta: null }))}
        taken={occupants.filter((m) => !m.ended_on).map((m) => m.person_id)}
        submitLabel={(n) => (n > 1 ? `Add ${n} people` : "Add")}
        onSubmit={async (ids) => {
          const names = new Map((members.data || []).map((m) => [m.person_id as string, m.display_name]));
          try {
            await addEach(ids, (k) => names.get(k) || "Someone", (person_id) => call(`${base}/members/`, { method: "POST", body: JSON.stringify({ person_id, occupancy: livesAs }) }), errorText);
          } finally {
            await load();
          }
          toast("Added.");
        }}
        onClose={() => setAddingPeople(false)}
      >
        <View style={{ marginTop: 12 }}>
          <Chips label="Lives here as" value={livesAs} onChange={setLivesAs} options={OCCUPANCY.map((o) => ({ id: o, label: labelFor(o) }))} />
        </View>
      </PeopleSheet>
      <DietarySheet open={dietary} onClose={() => setDietary(false)} onSave={(body) => post("dietary", body, "Recorded.")} />
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="Household" recordId={id} />
    </Screen>
  );
}

/** Add your own dietary need; you choose whether whoever cooks sees it. */
function DietarySheet({ open, onClose, onSave }: { open: boolean; onClose: () => void; onSave: (body: object) => Promise<void> }) {
  const { colors } = useTheme();
  const [kind, setKind] = useState<string>("preference");
  const [text, setText] = useState("");
  const [share, setShare] = useState<"no" | "yes">("no");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setKind("preference");
      setText("");
      setShare("no");
      setError(null);
    }
  }, [open]);
  return (
    <Sheet open={open} title="Your dietary need" onClose={onClose}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>Kind</Text>
      <Chips label="Kind" value={kind} options={DIETARY_KINDS.map((k) => ({ id: k, label: labelFor(k) }))} onChange={setKind} />
      <View style={{ marginTop: 16 }}>
        <TextField label="Describe it" value={text} onChangeText={setText} multiline style={{ minHeight: 80, textAlignVertical: "top" }} error={error} />
      </View>
      <Segmented label="Share with whoever cooks?" value={share} onChange={setShare} options={[{ id: "no", label: "Don't share" }, { id: "yes", label: "Share with cooks" }]} />
      <Body tone="secondary" style={{ marginVertical: 12, fontSize: 13 }}>The household sees preferences and religious practices. Allergies and medical needs go only to the coordinators, and to cooks if you share them.</Body>
      <PrimaryButton
        label="Save"
        busy={busy}
        onPress={async () => {
          if (!text.trim()) return setError("Describe it.");
          setBusy(true);
          setError(null);
          try {
            await onSave({ kind, text: text.trim(), share_with_cooks: share === "yes" });
            onClose();
          } catch (err) {
            setError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}
