"use client";

/**
 * Sending money "to be recorded" from a family place's Money section when the console can't record there directly, and what
 * the console sent, with Take it back. The sender never sees the book. Buttons come from the server's flags.
 */
import { useCallback, useEffect, useState } from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { text } from "@/components/ui/FormDialog";
import { formatDate } from "@/lib/format";
import { toneClass } from "@/lib/moneyPages";
import { canOfferSend, canTakeBack, forPlace, sendBody, sendProblem, sentAmount, sentTone, type SendPlace, type Submission } from "@/lib/submissions";
import { errorMessage } from "@/lib/useApi";
import { send, today } from "./lib";

const LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
const ROW = { padding: "8px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 12 } as const;

export function PlaceSending({ kind, id, recordsDirectly, shown, currency }: { kind: "business" | "property"; id: string; recordsDirectly: boolean; shown: boolean; currency?: string }) {
  const [place, setPlace] = useState<SendPlace | undefined>();
  const [sent, setSent] = useState<Submission[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [places, mine] = await Promise.all([send<SendPlace[]>("/submissions/places/", "GET"), send<Submission[]>("/submissions/", "GET")]);
      setPlace(places.find((p) => p.kind === kind && p.id === id));
      setSent(forPlace(mine, kind, id));
    } catch {
      setPlace(undefined);
      setSent([]);
    }
  }, [kind, id]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  function ask() {
    void askForm({
      title: "Send to be recorded", submitLabel: "Send",
      fields: [
        { name: "direction", label: "What happened?", type: "select", required: true, defaultValue: "in", options: [{ value: "in", label: "Money came in" }, { value: "out", label: "Money went out" }] },
        { name: "amount", label: currency ? `Amount (${currency})` : "Amount", type: "money", required: true, currency },
        { name: "date", label: "Date", type: "date", required: true, defaultValue: today(), max: today() },
        { name: "description", label: "What for?", type: "text", required: true },
      ],
      onSubmit: async (v) => {
        const body = { direction: text(v, "direction"), amount: text(v, "amount"), date: text(v, "date"), description: text(v, "description") };
        const problem = sendProblem(body);
        if (problem) throw new Error(problem);
        await send("/submissions/", "POST", sendBody(kind, id, body));
        await load();
        setInfo("Sent. It is not recorded until someone confirms it.");
      },
    });
  }
  async function takeBack(s: Submission) {
    if (!(await askConfirm("It will not be recorded.", { title: "Take it back?", confirmLabel: "Take it back", destructive: true }))) return;
    try {
      await send(`/submissions/${s.id}/withdraw/`, "POST");
      await load();
      setInfo("Taken back.");
    } catch (err) {
      setError(errorMessage(err, "Could not take it back"));
    }
  }

  const offer = canOfferSend(place, recordsDirectly);
  if (!offer && !sent.length) return null;
  return (
    <div aria-label="Sent to be recorded">
      <h4>Sent to be recorded {offer ? <Button type="button" size="small" variant="secondary" onClick={ask}>Send to be recorded</Button> : null}</h4>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      {sent.length ? (
        <ul style={LIST}>
          {sent.map((s) => (
            <li key={s.id} style={ROW}>
              <span>{s.description || "Money"} <span className="muted small">{[formatDate(s.date), s.direction === "in" ? "Money in" : "Money out", s.status_label, s.reason || null].filter(Boolean).join(" \u00b7 ")}</span>
                {canTakeBack(s) ? <> <Button type="button" size="small" variant="quiet" onClick={() => void takeBack(s)}>Take it back</Button></> : null}</span>
              <strong className={`num ${shown ? toneClass(sentTone(s)) : ""}`}>{sentAmount(s, shown)}</strong>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
