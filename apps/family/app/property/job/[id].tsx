import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Body, ErrorNote, Facts, Meta, PrimaryButton, Screen, SectionHead, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { FormSheet, type FormField } from "@/design/forms";
import { loadError } from "@/lib/api";
import { priorityLabel, statusTone } from "@/lib/format";
import { moneyProblem, type Job } from "@/lib/property";
import { useSession } from "@/lib/session";
import { useRefocus } from "@/lib/useRefocus";

type Form = { title: string; fields: FormField[]; submitLabel: string; run: (v: Record<string, string>) => Promise<void> };

/** A repair given to me as a contractor: the work, the property's name and address, and the buttons the server allows. */
export default function JobScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<Form | null>(null);

  const load = useCallback(async () => {
    try {
      setJob(await call<Job>(`/properties/jobs/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the job"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);
  useRefocus(() => void load());

  const send = useCallback(
    async (action: string, body: object, done: string) => {
      setJob(await call<Job>(`/properties/jobs/${id}/${action}/`, { method: "POST", body: JSON.stringify(body) }));
      toast(done);
    },
    [call, id, toast],
  );

  if (!job) return <Screen back title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;

  return (
    <Screen name={job.description} back>
      <Title size={25}>{job.description}</Title>
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, alignItems: "center" }}>
        <StatusDot label={job.status_label} tone={statusTone(job.status)} />
      </View>
      <Meta style={{ marginTop: 6 }}>{[job.reference, job.category_label, priorityLabel(job.priority)].join(" · ")}</Meta>
      <SectionHead title="The job" />
      <Facts items={[["Where", job.property.name], ["Address", job.property.address || null], ["What was done", job.completion_note || null]]} />
      {job.allowed.includes("start") ? (
        <View style={{ marginTop: 16 }}>
          <PrimaryButton label="Start the job" onPress={() => void send("start", {}, "Started.")} />
        </View>
      ) : null}
      {job.allowed.includes("complete") ? (
        <View style={{ marginTop: 12 }}>
          <PrimaryButton
            label="Mark it done"
            onPress={() =>
              setForm({
                title: "Mark the job done",
                submitLabel: "Mark done",
                fields: [
                  { name: "note", label: "What was done?", required: true, multiline: true },
                  { name: "cost", label: "Cost", required: true, money: true, check: (v) => moneyProblem(v) },
                ],
                run: (v) => send("complete", { note: v.note, actual_cost: v.cost }, "Marked done."),
              })
            }
          />
        </View>
      ) : null}
      {!job.allowed.length ? <Body tone="secondary" style={{ marginTop: 16 }}>Nothing more for you to do here.</Body> : null}
      {error ? <ErrorNote message={error} /> : null}
      <FormSheet
        open={Boolean(form)}
        title={form?.title || ""}
        fields={form?.fields || []}
        submitLabel={form?.submitLabel || ""}
        onSubmit={async (v) => {
          await form?.run(v);
        }}
        onClose={() => setForm(null)}
      />
    </Screen>
  );
}
