"use client";

import { useEffect, useState } from "react";
import { askConfirm } from "@/components/ui/ask";
import { formatRelative } from "@/lib/format";
import { ActionCardView } from "./ActionCardView";
import { TaskCardView } from "./TaskCardView";
import type { ActivityItem } from "./types";
import { assistantApi, said } from "./useAsk";

const idOf = (i: ActivityItem) => (i.type === "task" ? i.task.id : i.action.id);
const over = (i: ActivityItem) => (i.type === "task" ? !["running", "waiting", "planned"].includes(i.task.status) : i.action.status !== "waiting");

/** Everything FamilyAI was asked to do here, newest first, and how each ended. */
export function Activity({ onOpen }: { onOpen: (href: string) => void }) {
  const [items, setItems] = useState<ActivityItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    assistantApi<ActivityItem[]>("activity/").then(setItems).catch((err) => setError(said(err, "Couldn't load the activity")));
  }, []);
  const put = (next: ActivityItem) => setItems((all) => all && all.map((i) => (idOf(i) === idOf(next) ? next : i)));

  async function remove(item: ActivityItem) {
    if (!(await askConfirm("It leaves this list. What it made stays.", { title: "Remove from the list?", confirmLabel: "Remove", destructive: true }))) return;
    try {
      await assistantApi(item.type === "task" ? `tasks/${idOf(item)}/` : `activity/actions/${idOf(item)}/`, { method: "DELETE" });
      setItems((all) => all && all.filter((i) => idOf(i) !== idOf(item)));
    } catch (err) {
      setError(said(err, "Couldn't remove it"));
    }
  }

  if (error) return <p className="notice notice-error" role="alert">{error}</p>;
  if (!items) return <p className="muted" role="status">Loading</p>;
  if (!items.length) return <p className="empty-line">Nothing yet. Ask FamilyAI to do something, like adding a task.</p>;
  return (
    <ul className="ai-list">
      {items.map((i) => (
        <li key={idOf(i)}>
          <div className="ai-row">
            <span className="muted small">{formatRelative(i.at)}</span>
            {over(i) ? <button type="button" className="ui-btn quiet small" onClick={() => void remove(i)}>Remove</button> : null}
          </div>
          {i.type === "task"
            ? <TaskCardView task={i.task} onOpen={onOpen} onChange={(task) => put({ ...i, task })} />
            : <ActionCardView card={i.action} onOpen={onOpen} onChange={(action) => put({ ...i, action })} />}
        </li>
      ))}
    </ul>
  );
}
