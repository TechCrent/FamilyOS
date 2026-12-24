"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { askConfirm, askText } from "@/components/ui/ask";
import { assistantApi, said } from "./useAsk";

type Overview = { enabled: boolean; count: number; limit: number; memories: { id: string; text: string; kind_label: string; origin_label: string }[] };

/** What FamilyAI remembers for the console. Members' memories are theirs and never show here. */
export function Memory() {
  const [data, setData] = useState<Overview | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    assistantApi<Overview>("memory/").then(setData).catch((err) => setError(said(err, "Couldn't load the memories")));
  }, []);

  async function run(work: () => Promise<Overview>) {
    setError(null);
    try {
      setData(await work());
      return true;
    } catch (err) {
      setError(said(err, "That didn't work. Try again."));
      return false;
    }
  }
  const send = (path: string, method: string, body?: object) => assistantApi<Overview>(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
  const again = () => assistantApi<Overview>("memory/");

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => send("memory/", "POST", { text }))) setText("");
  }
  async function change(id: string, now: string) {
    const next = await askText("Memory", { title: "Change this memory", defaultValue: now });
    if (next && next.trim() !== now) await run(async () => { await send(`memory/${id}/`, "PATCH", { text: next }); return again(); });
  }
  async function forgetAll() {
    if (await askConfirm("FamilyAI forgets everything it remembers here.", { title: "Delete all memories?", confirmLabel: "Delete all", destructive: true })) {
      await run(() => send("memory/", "DELETE"));
    }
  }

  if (!data) return error ? <p className="notice notice-error" role="alert">{error}</p> : <p className="muted" role="status">Loading</p>;
  return (
    <div className="ai-settings">
      <Checkbox label="Remember things I tell you" checked={data.enabled} onChange={(e) => { const on = e.target.checked; void run(() => send("memory/", "PUT", { enabled: on })); }} />
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}
      {data.enabled ? (
        <form className="inline-add" onSubmit={(e) => void add(e)}>
          <input aria-label="Something to remember" placeholder="Something to remember" maxLength={200} value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" size="small" disabled={text.trim().length < 3}>Add</Button>
        </form>
      ) : null}
      {data.memories.length ? (
        <>
          <ul className="ai-list tight">
            {data.memories.map((m) => (
              <li key={m.id} className="ai-row">
                <span>{m.text}<small className="muted">{m.kind_label} · {m.origin_label}</small></span>
                <button type="button" className="ui-btn quiet small" onClick={() => void change(m.id, m.text)}>Change</button>
                <button type="button" className="ui-btn quiet small" onClick={() => void run(async () => { await send(`memory/${m.id}/`, "DELETE"); return again(); })}>Forget</button>
              </li>
            ))}
          </ul>
          <div><Button type="button" size="small" variant="destructive" onClick={() => void forgetAll()}>Delete all</Button></div>
        </>
      ) : <p className="empty-line">{data.enabled ? "Nothing yet." : "Memory is off."}</p>}
    </div>
  );
}
