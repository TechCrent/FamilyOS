"use client";

/**
 * Operations, Records: five short answers at the top, and the section behind each one below. The services themselves
 * are on Overview; nothing here deploys, restores or repeats anything.
 */
import { useCallback, useEffect, useState, type KeyboardEvent } from "react";
import { Archive, Cog, GitCommitHorizontal, Router, TriangleAlert } from "lucide-react";
import { Notice } from "@/components/ui/Notice";
import { apiFetch } from "@/lib/api";
import { TABS, tiles, type AccessRequest, type BackupList, type Change, type Equipment, type Incident, type Records, type Release, type Summary, type TabKey } from "@/lib/opsRecords";
import { Dot } from "../OverviewParts";
import { Jobs } from "./Jobs";
import { Backups, EquipmentAndAccess, Problems, Versions } from "./Lists";
import { askWith, ctx, type Actions } from "./shared";

const ICONS = { jobs: Cog, backups: Archive, problems: TriangleAlert, versions: GitCommitHorizontal, equipment: Router };
const KEYS = Object.keys(TABS) as TabKey[];
const TONE_STATUS = { ok: "ok", warning: "degraded", danger: "down", muted: "skipped" };

async function loadAll(): Promise<Records> {
  const [summary, backups, incidents, releases, changes, access, equipment] = await Promise.all([
    apiFetch<Summary>("/ops/records-summary/", ctx()),
    apiFetch<BackupList>("/ops/backups/", ctx()),
    apiFetch<Incident[]>("/ops/incidents/", ctx()),
    apiFetch<Release[]>("/ops/releases/", ctx()),
    apiFetch<Change[]>("/ops/changes/", ctx()),
    apiFetch<{ results: AccessRequest[] }>("/ops/privileged-access/", ctx()),
    apiFetch<Equipment[]>("/ops/inventory/", ctx()),
  ]);
  return { summary, backups, incidents, releases, changes, access: access.results, equipment };
}

export function OperationsRecords() {
  const [records, setRecords] = useState<Records | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<TabKey>("jobs");

  const load = useCallback(async () => {
    try {
      setRecords(await loadAll());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the records");
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(() => {
      const asked = new URLSearchParams(window.location.search).get("tab");
      if (asked && KEYS.includes(asked as TabKey)) setTab(asked as TabKey);
      return load();
    });
  }, [load]);

  async function send(path: string, body: unknown) {
    setBusy(true);
    try {
      await apiFetch(path, { method: "POST", ...ctx(), body: JSON.stringify(body) });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  const act: Actions = { busy, send: (path, body) => void send(path, body), ask: askWith(() => void load()) };
  function open(next: TabKey) {
    setTab(next);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", next); // Refresh and Back return to it
    window.history.replaceState(window.history.state, "", url);
  }
  function onKey(e: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = KEYS[(KEYS.indexOf(tab) + step + KEYS.length) % KEYS.length];
    open(next);
    document.getElementById(`records-tab-${next}`)?.focus();
  }
  return (
    <div className="ops-records">
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {records ? (
        <>
          <div className="ops-tiles" role="tablist" aria-label="Records">
            {tiles(records).map((tile, i) => {
              const Icon = ICONS[tile.tab];
              const chosen = tile.tab === tab;
              return (
                <button key={tile.tab} id={`records-tab-${tile.tab}`} type="button" role="tab" aria-selected={chosen} aria-controls="records-panel"
                  tabIndex={chosen ? 0 : -1} className="ops-tile" style={{ animationDelay: `${i * 40}ms` }}
                  onClick={() => open(tile.tab)} onKeyDown={onKey}>
                  <span className="ops-tile-name"><Icon size={16} aria-hidden="true" /> {TABS[tile.tab]} <Dot status={TONE_STATUS[tile.tone]} /></span>
                  <strong>{tile.line}</strong>
                  <span className="muted small">{tile.more}</span>
                </button>
              );
            })}
          </div>
          <div key={tab} id="records-panel" role="tabpanel" aria-labelledby={`records-tab-${tab}`} className="ops-records-panel">
            {tab === "jobs" ? <Jobs jobs={records.summary.jobs} /> : null}
            {tab === "backups" ? <Backups records={records} act={act} /> : null}
            {tab === "problems" ? <Problems records={records} act={act} /> : null}
            {tab === "versions" ? <Versions records={records} act={act} /> : null}
            {tab === "equipment" ? <EquipmentAndAccess records={records} act={act} /> : null}
          </div>
        </>
      ) : error ? null : <p className="muted">Loading…</p>}
    </div>
  );
}
