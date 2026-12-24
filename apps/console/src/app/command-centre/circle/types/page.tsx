"use client";

/** Circle → Member types: the family's editable list. A retired type stays on the people who have it. */
import { useCallback, useEffect, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Status } from "@/components/ui/Status";
import { circle, type MemberType } from "../lib";

export default function CircleTypes() {
  const [types, setTypes] = useState<MemberType[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const load = useCallback(() => circle<MemberType[]>("/types/").then(setTypes).catch((e: Error) => setError(e.message)), []);
  useEffect(() => {
    void load();
  }, [load]);

  function edit(t?: MemberType) {
    void askForm({
      title: t ? `Change ${t.name}` : "Add a member type",
      submitLabel: t ? "Save" : "Add",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, defaultValue: t?.name },
        { name: "description", label: "What it means (optional)", type: "text", defaultValue: t?.description },
      ],
      onSubmit: async (v) => {
        const body = { name: text(v, "name"), description: text(v, "description") };
        await (t ? circle(`/types/${t.id}/`, "PATCH", body) : circle("/types/", "POST", body));
        setNotice(t ? `Saved ${body.name}.` : `Added ${body.name}.`);
        await load();
      },
    });
  }

  async function retire(t: MemberType, retired: boolean) {
    try {
      await circle(`/types/${t.id}/`, "PATCH", { retired });
      setNotice(retired ? `${t.name} retired. People who have it keep it.` : `${t.name} is offered again.`);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div>
      <PageHeader title="Member types" intro="How someone is connected to the family. A person can have more than one. Retiring a type stops it being offered, but people who have it keep it."
        action={<NewButton onClick={() => edit()}>Add a type</NewButton>} />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      {!types ? <LoadState label="Loading member types" /> : (
        <table className="ui-table">
          <thead><tr><th>Type</th><th>People</th><th /></tr></thead>
          <tbody>
            {types.map((t) => (
              <tr key={t.id}>
                <td><strong>{t.name}</strong> {t.retired ? <Status tone="neutral">Retired</Status> : null}<div className="muted small">{t.description}</div></td>
                <td className="num">{t.people ?? 0}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <Button type="button" size="small" variant="quiet" onClick={() => edit(t)}>Change</Button>
                  <Button type="button" size="small" variant="quiet" onClick={() => void retire(t, !t.retired)}>{t.retired ? "Bring back" : "Retire"}</Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
