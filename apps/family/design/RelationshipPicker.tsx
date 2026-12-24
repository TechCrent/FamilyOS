/**
 * Recording how two people are related (PH-013): finish the sentence, and see it before saving. The two people take
 * their places (a parent above, a spouse beside), and the sentence is read back both ways.
 */
import { useEffect, useRef, useState } from "react";
import { Animated, Easing, Text, useWindowDimensions, View } from "react-native";
import { ArrowUpDown } from "lucide-react-native";
import { initials } from "@/lib/people";
import { COMMON_CHOICES, describeChoice, midSentence, relationshipChoices, sentenceNames, shortRole, swapChoice, type Place } from "@/lib/relationships";
import { Avatar } from "./Avatar";
import { FONT } from "./fonts";
import { Appear, Pop, Tap } from "./Motion";
import { useReducedMotion } from "./motionSetting";
import { useTheme } from "./theme";
import { Body, Chips, Dropdown, greenText, Meta, TextField } from "./ui";

export type RelatedPerson = { name: string; photoOf?: string | null; remembered?: boolean };

const AVATAR = 56;
const NODE_WIDTH = 132;
const LINE = 30;
const LARGEST_TEXT = 1.4;

/** Where the subject and the anchor stand, as offsets from the middle of the picture's top edge. */
function spots(place: Place, spread: number, drop: number) {
  if (place === "beside") return { subject: { x: -spread, y: drop / 2 }, anchor: { x: spread, y: drop / 2 } };
  const [top, bottom] = [{ x: 0, y: 0 }, { x: 0, y: drop }];
  return place === "above" ? { subject: top, anchor: bottom } : { subject: bottom, anchor: top };
}

/** A value that springs to its target; it is simply there the first time, and when motion is reduced. */
function useGlide(target: number, still: boolean) {
  const value = useRef(new Animated.Value(target)).current;
  useEffect(() => {
    if (still) { value.setValue(target); return; }
    const run = Animated.spring(value, { toValue: target, speed: 11, bounciness: 7, useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [target, value, still]);
  return value;
}

function Node({ person, role, x, y, width }: { person: RelatedPerson; role: string | null; x: number; y: number; width: number }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const [left, top] = [useGlide(x, still), useGlide(y, still)];
  return (
    <Animated.View style={{ position: "absolute", top: 0, left: "50%", marginLeft: -width / 2, width, alignItems: "center", transform: [{ translateX: left }, { translateY: top }] }}>
      <Avatar letters={initials(person.name)} size={AVATAR} muted={person.remembered} photoOf={person.photoOf} />
      <Text numberOfLines={1} maxFontSizeMultiplier={LARGEST_TEXT} style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14, lineHeight: 20, marginTop: 4 }}>{person.name}</Text>
      {role ? (
        <Appear key={role}>
          <Text numberOfLines={1} maxFontSizeMultiplier={LARGEST_TEXT} style={{ color: greenText(colors), fontFamily: FONT.strong, fontSize: 13, lineHeight: 18 }}>{shortRole(role.charAt(0).toUpperCase() + role.slice(1))}</Text>
        </Appear>
      ) : null}
    </Animated.View>
  );
}

/** The green line between them, drawn from its middle each time the relationship changes. */
function Link({ flat, at, size }: { flat: boolean; at: number; size: number }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const drawn = useRef(new Animated.Value(still ? 1 : 0)).current;
  useEffect(() => {
    if (still) { drawn.setValue(1); return; }
    const run = Animated.timing(drawn, { toValue: 1, duration: 260, delay: 180, easing: Easing.out(Easing.cubic), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [drawn, still]);
  return (
    <Animated.View style={{ position: "absolute", top: at, left: "50%", width: flat ? size : 2, height: flat ? 2 : size, marginLeft: flat ? -size / 2 : -1, borderRadius: 1,
      backgroundColor: colors.accent, opacity: drawn, transform: [flat ? { scaleX: drawn } : { scaleY: drawn }] }} />
  );
}

/** The two people in their places, with the sentence read both ways. */
export function RelationshipPreview({ subject, anchor, choice, customLabel, onSwap }: {
  subject: RelatedPerson; anchor: RelatedPerson; choice: string; customLabel?: string; onSwap?: (choice: string) => void;
}) {
  const { colors } = useTheme();
  const { fontScale } = useWindowDimensions();
  const [room, setRoom] = useState(0);
  const said = describeChoice(choice, customLabel);
  if (!said) return null;
  const names = sentenceNames(subject.name, anchor.name);
  const other = swapChoice(choice);
  // Name and role under each face, grown with the phone's text size.
  const node = AVATAR + 4 + 38 * Math.min(Math.max(fontScale, 1), LARGEST_TEXT);
  const drop = node + LINE + 8;
  const flat = said.place === "beside";
  const width = room ? Math.min(NODE_WIDTH, room / 2 - 8) : NODE_WIDTH;
  const spread = width / 2 + 10;
  const at = spots(said.place, spread, drop);
  const sentence = `${names.subject} is ${names.anchor}'s ${said.subjectIs}`;
  const reverse = said.anchorIs ? `${names.anchor} is ${midSentence(names.subject)}'s ${said.anchorIs}` : null;
  return (
    <Appear>
      <View style={{ borderRadius: 20, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, padding: 16, gap: 14 }}>
        <View importantForAccessibility="no-hide-descendants" accessibilityElementsHidden onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ height: drop + node }}>
          {flat ? <Link key="flat" flat at={drop / 2 + AVATAR / 2 - 1} size={spread * 2 - AVATAR - 12} /> : <Link key={choice} flat={false} at={node + 4} size={LINE} />}
          <Node person={anchor} role={said.anchorIs} x={at.anchor.x} y={at.anchor.y} width={width} />
          <Node person={subject} role={said.subjectIs} x={at.subject.x} y={at.subject.y} width={width} />
        </View>
        <View accessible accessibilityLiveRegion="polite" accessibilityLabel={reverse ? `${sentence}. ${reverse}.` : `${sentence}.`}>
          <Body style={{ fontFamily: FONT.bold, textAlign: "center" }}>{sentence}</Body>
          {reverse && reverse !== sentence ? <Meta style={{ textAlign: "center", marginTop: 2 }}>{reverse}</Meta> : null}
        </View>
        {other && onSwap ? <SwapButton onPress={() => onSwap(other)} turned={choice.endsWith(":to")} /> : null}
      </View>
    </Appear>
  );
}

function SwapButton({ onPress, turned }: { onPress: () => void; turned: boolean }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const turn = useGlide(turned ? 1 : 0, still);
  return (
    <Tap accessibilityRole="button" accessibilityLabel="Swap them round" onPress={onPress}
      style={{ alignSelf: "center", flexDirection: "row", alignItems: "center", gap: 8, minHeight: 48, paddingHorizontal: 18, borderRadius: 24, backgroundColor: colors["surface-2"] }}>
      <Animated.View style={{ transform: [{ rotate: turn.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "180deg"] }) }] }}>
        <ArrowUpDown size={18} color={colors.text} />
      </Animated.View>
      <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>Swap them round</Text>
    </Tap>
  );
}

/** "Esi is Kofi's …": the everyday answers as buttons, the rest in a list, then the picture. */
export function RelationshipPicker({ subject, anchor, types, value, onChange, customLabel = "", onCustomLabel }: {
  subject: RelatedPerson; anchor: RelatedPerson; types: readonly string[]; value: string; onChange: (choice: string) => void;
  customLabel?: string; onCustomLabel?: (label: string) => void;
}) {
  const names = sentenceNames(subject.name, anchor.name);
  const question = `${names.subject} is ${names.anchor}'s…`;
  const all = relationshipChoices(types);
  const common = all.filter((c) => COMMON_CHOICES.includes(c.id));
  const rest = all.filter((c) => !COMMON_CHOICES.includes(c.id));
  const inRest = rest.some((c) => c.id === value);
  return (
    <View style={{ gap: 10 }}>
      <Body style={{ fontFamily: FONT.bold }}>{question}</Body>
      <Chips label={question} value={value} options={common} onChange={onChange} />
      {rest.length ? <Pop on={inRest}><Dropdown label={question} placeholder="Another relationship" value={value} options={rest} onChange={onChange} /></Pop> : null}
      {value.startsWith("custom:") && onCustomLabel ? <TextField label="Name it, e.g. godmother" value={customLabel} onChangeText={onCustomLabel} autoCapitalize="none" /> : null}
      <RelationshipPreview subject={subject} anchor={anchor} choice={value} customLabel={customLabel} onSwap={onChange} />
    </View>
  );
}
