"use client";

/** What every section of the Records tab uses: loading, sending, and one plain list. */
import type { ReactNode } from "react";
import { askForm } from "@/components/ui/ask";
import type { FieldSpec, FormValues } from "@/components/ui/FormDialog";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";

export function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

export type Actions = {
  busy: boolean;
  /** Sends one action and reloads the lists. */
  send: (path: string, body: unknown) => void;
  /** A dialog that sends one record; errors stay in the dialog. */
  ask: (form: { title: string; submit: string; fields: FieldSpec[]; build: (v: FormValues) => [string, unknown]; destructive?: boolean }) => void;
};

export function askWith(reload: () => void): Actions["ask"] {
  return ({ title, submit, fields, build, destructive }) => {
    void askForm({
      title, submitLabel: submit, fields, destructive,
      onSubmit: async (v) => {
        const [path, body] = build(v);
        await apiFetch(path, { method: "POST", ...ctx(), body: JSON.stringify(body) });
        reload();
      },
    });
  };
}

export function Section({ title, intro, action, children }: { title: string; intro: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="ops-record-section">
      <div className="ops-record-head">
        <div><h2>{title}</h2><p className="muted small">{intro}</p></div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Row({ title, lines, side }: { title: ReactNode; lines: (string | null | false | undefined)[]; side?: ReactNode }) {
  return (
    <li>
      <span><strong>{title}</strong>
        {lines.filter(Boolean).map((line, i) => <span key={i} className="muted small block">{line}</span>)}</span>
      {side ? <span className="cluster">{side}</span> : null}
    </li>
  );
}

export function List({ empty, children }: { empty: string; children: ReactNode[] }) {
  return children.length ? <ul className="plain-list">{children}</ul> : <p className="empty-line">{empty}</p>;
}
