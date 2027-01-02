/** The steps of one kind of charge: "up to 100: free", "up to 1,000: 0.75%", "above: 7.50". Each box is typed; the server checks again. */
import { View } from "react-native";
import { Card, LinkButton, Meta } from "./ui";
import { MoneyField } from "./MoneyField";
import { TextField } from "./ui";
import { MAX_STEPS, emptyStep, type StepDraft } from "@/lib/charges";

export function ChargeSteps({ steps, onChange }: { steps: StepDraft[]; onChange: (s: StepDraft[]) => void }) {
  const list = steps.length ? steps : [emptyStep()];
  const set = (i: number, part: Partial<StepDraft>) => onChange(list.map((s, n) => (n === i ? { ...s, ...part } : s)));
  return (
    <View>
      {list.map((s, i) => {
        const last = i === list.length - 1;
        return (
          <Card key={i} style={{ marginBottom: 10 }}>
            <View style={{ padding: 12 }}>
              <Meta style={{ marginBottom: 6 }}>{last ? (list.length > 1 ? "Above that" : "Any amount") : `Step ${i + 1}`}</Meta>
              {last ? null : <MoneyField label="Up to" value={s.up_to} onChangeText={(up_to) => set(i, { up_to })} />}
              <MoneyField label="Flat charge" value={s.flat} onChangeText={(flat) => set(i, { flat })} />
              <TextField label="Percent (%)" value={s.percent} onChangeText={(percent) => set(i, { percent: percent.replace(/[^\d.]/g, "") })} keyboardType="decimal-pad" placeholder="0" />
              <MoneyField label="Lowest charge (optional)" value={s.min} onChangeText={(min) => set(i, { min })} />
              <MoneyField label="Highest charge (optional)" value={s.max} onChangeText={(max) => set(i, { max })} />
              {list.length > 1 ? <LinkButton label="Remove this step" danger onPress={() => onChange(list.filter((_, n) => n !== i))} /> : null}
            </View>
          </Card>
        );
      })}
      {list.length < MAX_STEPS ? <LinkButton label="Add a step" onPress={() => onChange([...list, emptyStep()])} /> : null}
    </View>
  );
}
