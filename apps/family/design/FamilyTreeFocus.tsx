/**
 * The family tree on a phone, one family at a time.
 * One person in the middle, parents above, partners beside, children below. Tapping a card
 * moves the middle to that person; tapping the middle card opens their profile. It opens on
 * the eldest recorded ancestor, and "Find me" walks down the line to you.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Animated, Pressable, ScrollView, Text, View } from "react-native";
import { router } from "expo-router";
import { ChevronRight, Expand, LocateFixed, Users } from "lucide-react-native";
import { FONT } from "./fonts";
import { WaitingDot } from "./WaitingDot";
import { useTheme } from "./theme";
import { BRAND, Meta, SecondaryButton } from "./ui";
import { eldestAncestor, indexFamily, lifeYears, lineDown, coupleWord, type TreeData, type TreePerson } from "@/lib/familyTree";
import { siblingNote } from "@/lib/relationships";

const LINE = 2;

function PersonCard({ person, me, middle, onPress, width }: { person: TreePerson; me: boolean; middle?: boolean; onPress: () => void; width?: number | `${number}%` }) {
  const { colors } = useTheme();
  const years = lifeYears(person);
  const quiet = person.deceased;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${person.name}${person.deceased ? ", remembered" : ""}${years ? `, ${years}` : ""}${me ? ", you" : ""}${person.unconfirmed ? ", waiting to be confirmed" : ""}. ${middle ? "Open profile" : "Move to them"}`}
      onPress={onPress}
      style={({ pressed }) => ({
        width,
        minHeight: middle ? 88 : 64,
        paddingHorizontal: middle ? 14 : 10,
        paddingVertical: middle ? 12 : 8,
        borderRadius: 14,
        backgroundColor: middle ? colors.elevated : colors.surface,
        borderWidth: me ? 2.5 : 1,
        borderColor: me ? BRAND : middle ? colors["text-muted"] : colors.border,
        opacity: pressed ? 0.8 : 1,
        justifyContent: "center",
      })}
    >
      <Text numberOfLines={2} style={{ color: quiet ? colors["text-secondary"] : colors.text, fontFamily: FONT.bold, fontSize: middle ? 18 : 14, lineHeight: middle ? 22 : 18 }}>
        {person.name}{person.deceased ? " †" : ""}
      </Text>
      {years ? <Text numberOfLines={1} style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: middle ? 14 : 12, marginTop: 2 }}>{years}</Text> : null}
      {middle && person.branch ? <Text numberOfLines={1} style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>{person.branch}</Text> : null}
      {me ? <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 11, marginTop: 2 }}>You</Text> : null}
      {person.unconfirmed ? <WaitingDot /> : null}
    </Pressable>
  );
}

/** A thin vertical line between rows, and a bar joining two parents. */
function Joint({ bar }: { bar?: boolean }) {
  const { colors } = useTheme();
  return (
    <View accessibilityElementsHidden importantForAccessibility="no" style={{ height: 22, alignItems: "center" }}>
      {bar ? <View style={{ position: "absolute", top: 0, left: "25%", right: "25%", height: LINE, backgroundColor: colors.border }} /> : null}
      <View style={{ width: LINE, flex: 1, backgroundColor: colors.border }} />
    </View>
  );
}

/** How a sibling is related, under their card: "Half-sibling, same mother". */
function Note({ text }: { text?: string }) {
  const { colors } = useTheme();
  return text ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 11, marginTop: 3, textAlign: "center" }}>{text}</Text> : null;
}

function Strip({ people, me, onPick, label, note }: { people: TreePerson[]; me: string | null; onPick: (id: string) => void; label: string; note?: (id: string) => string }) {
  // Two fit side by side; more scroll sideways.
  if (people.length <= 2) {
    return (
      <View accessibilityLabel={label} style={{ flexDirection: "row", gap: 10, justifyContent: "center" }}>
        {people.map((p) => <View key={p.id} style={{ width: "48%" }}><PersonCard person={p} me={p.id === me} width="100%" onPress={() => onPick(p.id)} /><Note text={note?.(p.id)} /></View>)}
      </View>
    );
  }
  return (
    <ScrollView horizontal accessibilityLabel={label} showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 10, paddingRight: 6, paddingTop: 5 }}>
      {people.map((p) => <View key={p.id} style={{ width: 150 }}><PersonCard person={p} me={p.id === me} width={150} onPress={() => onPick(p.id)} /><Note text={note?.(p.id)} /></View>)}
    </ScrollView>
  );
}

export function FamilyTreeFocus({ data, me, focus }: { data: TreeData; me: string | null; focus?: { id: string; at: number } | null }) {
  const { colors } = useTheme();
  const fam = useMemo(() => indexFamily(data), [data]);
  const root = useMemo(() => eldestAncestor(data, me), [data, me]);
  const [trail, setTrail] = useState<string[]>(() => (root ? [root.id] : []));
  const [showSiblings, setShowSiblings] = useState(false);
  const walking = useRef<ReturnType<typeof setTimeout>[]>([]);
  const slide = useRef(new Animated.Value(1)).current;
  const usedFocus = useRef<number | null>(null);

  const middleId = trail[trail.length - 1];
  const middle = middleId ? fam.person(middleId) : undefined;

  const stopWalk = () => {
    walking.current.forEach(clearTimeout);
    walking.current = [];
  };
  useEffect(() => stopWalk, []);

  // A person picked in the whole tree: used once, so a refresh doesn't jump back to them.
  useEffect(() => {
    if (!focus || usedFocus.current === focus.at) return;
    usedFocus.current = focus.at;
    if (fam.person(focus.id)) {
      stopWalk();
      moveTo(focus.id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.at, fam]);

  // Start again at the ancestor when the middle person is gone after a reload, or when the
  // ancestor changes (you became known) before anyone moved.
  useEffect(() => {
    setTrail((t) => {
      if (!root) return [];
      if (t.length <= 1 || !t.every((id) => fam.person(id))) return [root.id];
      return t;
    });
  }, [root, fam]);

  useEffect(() => {
    slide.setValue(0);
    Animated.timing(slide, { toValue: 1, duration: 220, useNativeDriver: true }).start();
    setShowSiblings(false);
  }, [middleId, slide]);

  function moveTo(id: string) {
    setTrail((t) => {
      const at = t.indexOf(id);
      return at >= 0 ? t.slice(0, at + 1) : [...t, id];
    });
  }

  function findMe() {
    if (!me || !fam.person(me)) return;
    stopWalk();
    // Down the line from the eldest ancestor, one generation at a time; if you married in,
    // the line goes to your partner and then across to you.
    let line = root ? lineDown(data, root.id, me) : null;
    if (!line && root) {
      for (const partner of fam.partners(me)) {
        const via = lineDown(data, root.id, partner.id);
        if (via) {
          line = [...via, me];
          break;
        }
      }
    }
    const steps = line || [me];
    setTrail([steps[0]]);
    steps.slice(1).forEach((id, i) => {
      walking.current.push(setTimeout(() => setTrail((t) => [...t, id]), 450 * (i + 1)));
    });
  }

  if (!middle) {
    return (
      <View style={{ paddingVertical: 32, alignItems: "center", gap: 8 }}>
        <Users size={28} color={colors["text-muted"]} />
        <Meta>No one has been added to the tree yet.</Meta>
      </View>
    );
  }

  const parents = fam.parents(middle.id);
  const partners = fam.partners(middle.id);
  const children = fam.children(middle.id);
  const siblings = fam.siblings(middle.id);
  const pick = (id: string) => {
    stopWalk();
    moveTo(id);
  };

  return (
    <View style={{ marginTop: 8 }}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel="Where you've been" contentContainerStyle={{ alignItems: "center", paddingVertical: 6 }}>
        {trail.map((id, i) => {
          const p = fam.person(id);
          if (!p) return null;
          const last = i === trail.length - 1;
          return (
            <View key={`${id}-${i}`} style={{ flexDirection: "row", alignItems: "center" }}>
              {i > 0 ? <ChevronRight size={14} color={colors["text-muted"]} /> : null}
              <Pressable accessibilityRole="button" accessibilityLabel={`Back to ${p.name}`} disabled={last} onPress={() => pick(id)} hitSlop={8} style={{ paddingHorizontal: 4, paddingVertical: 6 }}>
                <Text style={{ color: last ? colors.text : colors["text-muted"], fontFamily: last ? FONT.bold : FONT.strong, fontSize: 13 }}>{p.name.split(" ")[0]}</Text>
              </Pressable>
            </View>
          );
        })}
      </ScrollView>

      <View style={{ flexDirection: "row", gap: 10, marginTop: 4, marginBottom: 12 }}>
        {me && fam.person(me) ? (
          <View style={{ flex: 1 }}><SecondaryButton label="Find me" onPress={findMe} /></View>
        ) : null}
        <View style={{ flex: 1 }}><SecondaryButton label="Whole tree" onPress={() => router.push("/family-tree")} /></View>
      </View>

      <Animated.View style={{ opacity: slide, transform: [{ translateY: slide.interpolate({ inputRange: [0, 1], outputRange: [14, 0] }) }] }}>
        <Meta style={{ marginBottom: 6 }}>{parents.length ? (parents.length === 1 ? "Parent" : "Parents") : "No parents recorded"}</Meta>
        {parents.length ? (
          <>
            <Strip people={parents} me={me} onPick={pick} label="Parents" />
            <Joint bar={parents.length === 2} />
          </>
        ) : null}

        <View style={{ flexDirection: "row", gap: 10, alignItems: "stretch" }}>
          <View style={{ flex: partners.length ? 1.25 : 1 }}>
            <PersonCard person={middle} me={middle.id === me} middle onPress={() => router.push({ pathname: "/person/[id]", params: { id: middle.id } })} />
          </View>
          {partners.length ? (
            <View style={{ flex: 1, gap: 8 }}>
              {partners.map((p) => (
                <View key={p.id}>
                  <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 11, marginBottom: 2 }}>{coupleWord(p, fam.coupleKind(middle.id, p.id))}</Text>
                  <PersonCard person={p} me={p.id === me} onPress={() => pick(p.id)} />
                </View>
              ))}
            </View>
          ) : null}
        </View>

        {siblings.length ? (
          <View style={{ marginTop: 10 }}>
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ expanded: showSiblings }}
              onPress={() => setShowSiblings((s) => !s)}
              style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 12, minHeight: 36, borderRadius: 18, backgroundColor: colors["surface-2"] }}
            >
              <Users size={15} color={colors.text} />
              <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 12 }}>
                {siblings.length} {siblings.length === 1 ? "sibling" : "siblings"}{showSiblings ? "" : " · show"}
              </Text>
            </Pressable>
            {showSiblings ? <View style={{ marginTop: 8 }}><Strip people={siblings} me={me} onPick={pick} label="Siblings" note={(id) => siblingNote(fam.siblingKind(middle.id, id))} /></View> : null}
          </View>
        ) : null}

        {children.length ? (
          <>
            <Joint />
            <Meta style={{ marginBottom: 6 }}>{children.length === 1 ? "Child" : `Children · ${children.length}`}</Meta>
            <Strip people={children} me={me} onPick={pick} label="Children" />
          </>
        ) : (
          <Meta style={{ marginTop: 14 }}>No children recorded.</Meta>
        )}
      </Animated.View>

      <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginTop: 18 }}>
        <LocateFixed size={14} color={BRAND} />
        <Meta style={{ flex: 1 }}>You're outlined in green. Tap the middle card for a profile.</Meta>
      </View>
      {data.people.some((p) => p.unconfirmed) ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginTop: 4 }}>
          <View style={{ width: 14, alignItems: "center" }}><WaitingDot corner={false} /></View>
          <Meta style={{ flex: 1 }}>A green dot means someone else still has to confirm them.</Meta>
        </View>
      ) : null}
      <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginTop: 4 }}>
        <Expand size={14} color={colors["text-muted"]} />
        <Meta style={{ flex: 1 }}>Whole tree opens sideways; pinch to zoom.</Meta>
      </View>
    </View>
  );
}
