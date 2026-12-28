"use client";

import { useState } from "react";
import { askForm } from "@/components/ui/ask";
import { text } from "@/components/ui/FormDialog";
import { Button } from "@/components/ui/Button";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { errorMessage } from "@/lib/useApi";
import { call } from "./parts";

export type GroupRules = {
  id: string;
  title: string;
  description?: string;
  posting_policy?: string;
  mention_everyone_policy?: string;
  add_members_policy?: string;
  edit_info_policy?: string;
  history_visible_to_new_members?: boolean;
  can_edit_info?: boolean;
};

const MEMBERS_OR_ADMINS = [{ id: "everyone", label: "Every member" }, { id: "admins", label: "Admins only" }];
const WHO_AT_ALL = [{ id: "everyone", label: "Everyone" }, { id: "admins", label: "Admins" }, { id: "nobody", label: "No one" }];

const RULES: { field: "posting_policy" | "mention_everyone_policy" | "add_members_policy" | "edit_info_policy"; label: string; options: { id: string; label: string }[] }[] = [
  { field: "posting_policy", label: "Send messages", options: MEMBERS_OR_ADMINS },
  { field: "mention_everyone_policy", label: "Use @everyone", options: WHO_AT_ALL },
  { field: "add_members_policy", label: "Add members", options: MEMBERS_OR_ADMINS },
  { field: "edit_info_policy", label: "Change the name and description", options: MEMBERS_OR_ADMINS },
];

const WORDS: Record<string, string> = { everyone: "Every member", admins: "Admins only", nobody: "No one" };

/** Change the group's name and description (also offered from the chat's menu). */
export function editGroupInfo(group: GroupRules, onChanged: () => void) {
  void askForm({
    title: "Change name and description",
    submitLabel: "Save",
    fields: [
      { name: "title", label: "Name", type: "text", required: true, defaultValue: group.title, maxLength: 255 },
      { name: "description", label: "Description", type: "textarea", defaultValue: group.description || "" },
    ],
    onSubmit: async (v) => {
      await call(`/conversations/${group.id}/`, "PATCH", { title: text(v, "title"), description: text(v, "description") });
      onChanged();
    },
  });
}

/**
 * The group's rules, in one place. Only a group admin changes them: the server refuses anyone else, and the name
 * and description may also be changed by every member when the group allows it, so that is offered on its own.
 */
export function GroupSettings({ group, canChange, onChanged, onError }: {
  group: GroupRules; canChange: boolean; onChanged: () => void; onError: (e: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  async function save(run: () => Promise<unknown>) {
    setBusy(true);
    try {
      await run();
      onChanged();
    } catch (err) {
      onError(errorMessage(err, "That didn't change."));
    } finally {
      setBusy(false);
    }
  }
  const history = group.history_visible_to_new_members ? "yes" : "no";
  return (
    <section aria-label="Group settings" className="group-settings">
      <h3>Group settings</h3>
      {canChange ? (
        <div className="stack">
          {RULES.map((r) => (
            <label key={r.field} className="ui-field">
              {r.label}
              <SearchSelect aria-label={r.label} disabled={busy} value={group[r.field] || "everyone"}
                onChange={(e) => void save(() => call(`/conversations/${group.id}/policy/`, "POST", { [r.field]: e.target.value }))}>
                {r.options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
              </SearchSelect>
            </label>
          ))}
          <label className="ui-field">
            New members see earlier messages
            <SearchSelect aria-label="New members see earlier messages" disabled={busy} value={history}
              onChange={(e) => void save(() => call(`/conversations/${group.id}/`, "PATCH", { history_visible_to_new_members: e.target.value === "yes" }))}>
              <option value="yes">Yes</option>
              <option value="no">No</option>
            </SearchSelect>
          </label>
        </div>
      ) : (
        <ul className="plain-list">
          {RULES.map((r) => <li key={r.field}><span className="small"><strong>{r.label}:</strong> {WORDS[group[r.field] || "everyone"]}</span></li>)}
          <li><span className="small"><strong>New members see earlier messages:</strong> {group.history_visible_to_new_members ? "Yes" : "No"}</span></li>
        </ul>
      )}
      {group.can_edit_info ? <Button type="button" size="small" variant="quiet" onClick={() => editGroupInfo(group, onChanged)}>Change name and description</Button> : null}
    </section>
  );
}
