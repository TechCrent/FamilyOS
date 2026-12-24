import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { Body, Card, Chips, ErrorNote, Meta, PrimaryButton, Row, Screen, SecondaryButton, SectionHead, Segmented, Sheet, TextField, useToast } from "@/design/ui";
import { PersonSheet } from "@/design/forms";
import { errorText } from "@/lib/api";
import { labelFor, toDateParam } from "@/lib/format";
import { PRECISION, type FamilyOverview, type Member } from "@/lib/people";
import { GENDERS } from "@/lib/choices";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { DateField } from "@/design/DateField";
import { RelationshipPicker } from "@/design/RelationshipPicker";
import { choiceType, relationshipEnds } from "@/lib/relationships";
import { ISO_DATE, PEOPLE_FIRST_YEAR } from "@/lib/dates";

/** Add someone to the family. They show on the tree with a green dot until someone else confirms them. */
export default function NewPersonScreen() {
  const { call } = useSession();
  const toast = useToast();
  const overview = useApi<FamilyOverview>("/families/overview/");
  const everyone = useApi<Member[]>("/families/members/");
  // A new person can be put in a branch.
  const branches = useApi<{ id: string; name: string }[]>("/families/branches/");
  const [branch, setBranch] = useState("");
  const ov = overview.data;

  const [legal, setLegal] = useState("");
  const [preferred, setPreferred] = useState("");
  const [born, setBorn] = useState("");
  const [precision, setPrecision] = useState<string>("exact");
  const [place, setPlace] = useState("");
  const [gender, setGender] = useState("");
  const [deceased, setDeceased] = useState<"living" | "deceased">("living");
  const [other, setOther] = useState<string | null>(null);
  const [choice, setChoice] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<{ body: Record<string, unknown>; message: string } | null>(null);

  const people = (everyone.data || []).map((m) => ({ username: m.person_id, name: m.display_name, meta: [m.is_deceased ? "Remembered" : null, m.branch].filter(Boolean).join(" · ") || null }));
  const otherPerson = (everyone.data || []).find((m) => m.person_id === other);
  const types = (ov?.relationship_types || []).filter((t) => t !== "custom");

  async function send(body: Record<string, unknown>) {
    // Same action and payload as the console's "Add a person".
    await call("/families/actions/submit-person/", { method: "POST", body: JSON.stringify(body) });
    toast("Added. Someone else in the family confirms them.");
    router.back();
  }

  async function submit() {
    if (!legal.trim()) return setError("Write their legal name.");
    if (born && !ISO_DATE.test(born)) return setError("Write the date of birth as day/month/year, e.g. 14/03/1958.");
    if (other && !choice) return setError(`Choose how they're related to ${otherPerson?.display_name || "them"}.`);
    const body: Record<string, unknown> = {
      legal_name: legal.trim(),
      preferred_name: preferred.trim(),
      date_of_birth: born.trim(),
      birth_date_precision: precision,
      gender,
      place_of_birth: place.trim(),
      is_deceased: deceased === "deceased",
      branch_id: branch,
    };
    if (other) {
      const newIsFrom = relationshipEnds(choice, "new", other).from_person_id === "new";
      body.relationship = { other_person_id: other, relationship_type: choiceType(choice), direction: newIsFrom ? "new_to_other" : "other_to_new" };
    }
    setBusy(true);
    setError(null);
    try {
      await send(body);
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate({ body, message: errorText(err) });
      else setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back bell={false} title="Add a person" lead="They show on the tree straight away, with a green dot until someone else confirms them.">
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      <SectionHead title="Who they are" />
      <TextField label="Legal name" value={legal} onChangeText={setLegal} autoCapitalize="words" />
      <TextField label="Preferred name (optional)" value={preferred} onChangeText={setPreferred} autoCapitalize="words" />
      <Segmented label="Living or remembered" value={deceased} onChange={setDeceased} options={[{ id: "living", label: "Living" }, { id: "deceased", label: "Deceased" }]} />
      <View style={{ marginTop: 16 }}>
        <DateField label="Date of birth (optional)" value={born} onChange={setBorn} max={toDateParam(new Date())} firstYear={PEOPLE_FIRST_YEAR} />
      </View>
      {born.trim() ? (
        <>
          <Meta style={{ marginTop: -8, marginBottom: 2 }}>How sure is that date?</Meta>
          <Chips label="How sure is that date" value={precision} onChange={setPrecision} options={PRECISION.map((p) => ({ id: p, label: labelFor(p) }))} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <TextField label="Place of birth (optional)" value={place} onChangeText={setPlace} autoCapitalize="words" />
      <Segmented label="Gender" value={gender} onChange={setGender} options={[...GENDERS.map((g) => ({ id: g.value, label: g.label })), { id: "", label: "Not sure" }]} />
      <View style={{ height: 16 }} />
      {(branches.data || []).length ? (
        <Chips label="Branch (optional)" value={branch} onChange={setBranch}
          options={[{ id: "", label: "None" }, ...(branches.data || []).map((b) => ({ id: b.id, label: b.name }))]} />
      ) : null}

      <SectionHead title="How they connect" />
      <Card>
        <Row title="Related to" meta={otherPerson?.display_name || "Optional: link them to someone already recorded"} onPress={() => setChoosing(true)} />
      </Card>
      {otherPerson ? (
        <View style={{ marginTop: 16 }}>
          <RelationshipPicker
            subject={{ name: preferred.trim() || legal.trim() || "The new person", remembered: deceased === "deceased" }}
            anchor={{ name: otherPerson.display_name, photoOf: otherPerson.has_photo ? otherPerson.person_id : null, remembered: otherPerson.is_deceased }}
            types={types} value={choice} onChange={setChoice} />
        </View>
      ) : null}

      <View style={{ marginTop: 24 }}>
        <PrimaryButton label="Add person" onPress={submit} busy={busy} disabled={!ov} />
      </View>

      <PersonSheet open={choosing} title="Related to" people={people} selected={other} onPick={setOther} onClose={() => setChoosing(false)} allowNone="Nobody for now" />
      <Sheet open={Boolean(duplicate)} title="Possible duplicate" onClose={() => setDuplicate(null)}>
        <Body tone="secondary" style={{ marginBottom: 16 }}>{duplicate?.message || ""}</Body>
        <View style={{ gap: 10 }}>
          <SecondaryButton label="Go back and check" onPress={() => setDuplicate(null)} />
          <PrimaryButton
            label="Add anyway"
            onPress={async () => {
              if (!duplicate) return;
              const body = { ...duplicate.body, confirm_duplicate: true };
              setDuplicate(null);
              try {
                await send(body);
              } catch (err) {
                setError(errorText(err));
              }
            }}
          />
        </View>
      </Sheet>
    </Screen>
  );
}
