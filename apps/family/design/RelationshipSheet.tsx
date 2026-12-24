import { useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { choiceType, describeChoice, relationshipEnds } from "@/lib/relationships";
import { ISO_DATE } from "@/lib/dates";
import { DateField } from "./DateField";
import { RelationshipPicker, type RelatedPerson } from "./RelationshipPicker";
import { Card, ErrorNote, PrimaryButton, Row, Sheet } from "./ui";
import { PersonSheet } from "./forms";

export type NewRelationship = { relationship_type: string; custom_label: string; from_person_id: string; to_person_id: string; start_date: string | null };
type Other = { id: string; name: string; photoOf?: string | null };

/** Link someone already recorded to `person`: who, how, and a picture of it before it's saved. */
export function RelationshipSheet({ person, others, types, onSave, onClose }: {
  person: RelatedPerson & { id: string }; others: Other[]; types: readonly string[];
  onSave: (r: NewRelationship) => Promise<void>; onClose: () => void;
}) {
  const [otherId, setOtherId] = useState<string | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [choice, setChoice] = useState("");
  const [customLabel, setCustomLabel] = useState("");
  const [since, setSince] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const other = others.find((o) => o.id === otherId);
  const ready = Boolean(other && describeChoice(choice, customLabel));

  async function save() {
    if (!other || !ready) return;
    if (since && !ISO_DATE.test(since)) return setError("Write the date as day/month/year, e.g. 14/03/1958.");
    setBusy(true);
    setError(null);
    try {
      await onSave({
        relationship_type: choiceType(choice), custom_label: choiceType(choice) === "custom" ? customLabel.trim() : "",
        ...relationshipEnds(choice, other.id, person.id), start_date: since || null,
      });
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open title={`Add a relationship for ${person.name.split(" ")[0]}`} onClose={onClose}>
      <Card>
        <Row title="Who" meta={other?.name || "Choose someone in the family"} onPress={() => setChoosing(true)} />
      </Card>
      {other ? (
        <View style={{ marginTop: 16, gap: 16 }}>
          <RelationshipPicker subject={other} anchor={person} types={types} value={choice} onChange={setChoice} customLabel={customLabel} onCustomLabel={setCustomLabel} />
          <DateField label="Since (optional)" value={since} onChange={setSince} />
        </View>
      ) : null}
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      <View style={{ marginTop: 16 }}>
        <PrimaryButton label="Add relationship" onPress={() => void save()} busy={busy} disabled={!ready} />
      </View>
      <PersonSheet open={choosing} title="Who" people={others.map((o) => ({ username: o.id, name: o.name, meta: null }))} selected={otherId} onPick={setOtherId} onClose={() => setChoosing(false)} />
    </Sheet>
  );
}
