"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { Status } from "@/components/ui/Status";
import { formatDate, labelFor } from "@/lib/format";
import { askHouseholdTask, type HouseholdChoice } from "@/lib/householdTasks";
import { useResource } from "@/lib/useApi";

type Row = { id: string; title: string; status: string; overdue: boolean; due_date: string | null; assignees: string[]; for_name?: string | null };
const OPEN = "draft,proposed,awaiting_assignment,assigned,accepted,in_progress,on_hold,blocked,under_review,rejected";

/** The household's open tasks: the same ones as on the Tasks page. */
export function HouseholdTasks({ householdId }: { householdId: string }) {
  const tasks = useResource<Row[]>(`/tasks/?household=${householdId}&status=${OPEN}`);
  const homes = useResource<HouseholdChoice[]>("/tasks/households/");
  const home = homes.data?.find((h) => h.id === householdId);
  const page = useLocalPages(tasks.data || [], 10);
  const [done, setDone] = useState(false);
  const nameOf = (username: string) => home?.people.find((p) => p.username === username)?.name || username;
  return (
    <>
      <div className="section-head">
        <h3>Tasks</h3>
        {home ? <Button type="button" size="small" onClick={() => void askHouseholdTask([home], () => { setDone(true); void tasks.reload(); })}>New task</Button> : null}
      </div>
      {tasks.error ? <Notice tone="error">{tasks.error.message}</Notice> : null}
      {done ? <Notice onDismiss={() => setDone(false)}>Task created.</Notice> : null}
      {tasks.data?.length ? (
        <>
          <ul className="plain-list">
            {page.results.map((t) => (
              <li key={t.id}>
                <span><Link href={`/command-centre/tasks?id=${t.id}`}>{t.title}</Link>
                  <span className="muted small block">{[t.for_name ? `For ${t.for_name}` : t.assignees.length ? `For ${t.assignees.map(nameOf).join(" or ")}` : "Nobody yet", t.due_date ? `Due ${formatDate(t.due_date)}` : null].filter(Boolean).join(" · ")}</span></span>
                <Status tone={t.overdue ? "danger" : ["accepted", "in_progress", "on_hold", "blocked", "under_review"].includes(t.status) ? "warning" : "neutral"}>{t.overdue ? "Overdue" : labelFor(t.status)}</Status>
              </li>
            ))}
          </ul>
          <Pager page={page} onChange={page.setPage} />
        </>
      ) : tasks.data ? <p className="muted">No open tasks.</p> : null}
    </>
  );
}
