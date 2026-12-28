"use client";

/**
 * Finance, Permissions: who can do what in each family and purpose fund, by fund or by person; the family-wide approvers; children's
 * money access (wider family access lives under Circle mode). Every change asks for a reason and goes
 * through the same server rules as everywhere else. The four views live in ./perm.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { type FormValues } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { TabStrip } from "@/components/ui/TabStrip";
import { usePersonNames } from "@/lib/addMany";
import { send } from "./lib";
import { Approvers } from "./perm/Approvers";
import { ByFund } from "./perm/ByFund";
import { Children } from "./perm/Children";
import { People } from "./perm/People";
import styles from "./perm/permissions.module.css";
import { LEVELS, type Change, type Data, type Field } from "./perm/types";

export { LEVELS };

type View = "funds" | "people" | "approvers" | "children";

export function PermissionsPage() {
  const personName = usePersonNames("username");
  const [data, setData] = useState<Data | null>(null);
  const [view, setView] = useState<View>("funds");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const latest = useRef(0);

  /** Reads the table. It never blanks the screen: what's shown stays until the new answer arrives. */
  const load = useCallback(async () => {
    const mine = ++latest.current;
    setRefreshing(true);
    try {
      const next = await send<Data>("/permissions/", "GET");
      if (mine === latest.current) { setData(next); setError(null); }
    } catch (err) {
      if (mine === latest.current) setError((err as Error).message || "Couldn't load the permissions.");
    } finally {
      if (mine === latest.current) setRefreshing(false);
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  /** A dialog that writes. When the server says yes the screen changes at once and refreshes quietly behind it. */
  const change: Change = useCallback((title, submitLabel, fields: Field[], run: (v: FormValues) => Promise<unknown>, done, options = {}) => {
    void askForm({
      title, submitLabel, fields, destructive: options.destructive,
      onSubmit: async (v) => {
        try {
          await run(v);
        } catch (err) {
          void load(); // part of it may have gone through: show what is true now
          throw err;
        }
        setNotice(done);
        if (options.patch) setData((d) => (d ? options.patch!(d) : d));
        void load();
      },
    });
  }, [load]);

  if (!data) {
    return error ? (
      <div>
        <Notice tone="error">{error}</Notice>
        <Button type="button" variant="secondary" onClick={() => { setError(null); void load(); }}>Try again</Button>
      </div>
    ) : <LoadState label="Loading permissions" />;
  }

  return (
    <section className={styles.root} aria-label="Finance permissions" data-tour="finance-permissions" aria-busy={refreshing}>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error} <Button type="button" variant="quiet" size="small" onClick={() => void load()}>Try again</Button></Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      <TabStrip label="Permissions views" value={view} onChange={(id) => setView(id as View)}
        tabs={[{ id: "funds", label: "By fund" }, { id: "people", label: "By person" }, { id: "approvers", label: "Family-wide approvers" }, { id: "children", label: "Children" }]} />
      <div className={styles.status} role="status">{refreshing ? "Updating…" : ""}</div>
      {view === "funds" ? <ByFund data={data} change={change} personName={personName} />
        : view === "people" ? <People data={data} />
        : view === "approvers" ? <Approvers data={data} change={change} />
        : <Children data={data} change={change} />}
    </section>
  );
}
