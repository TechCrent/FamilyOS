"use client";

/**
 * Operations overview: how the whole system is doing, in one view.
 * Refreshes every 30 s while the tab is visible. Technical operators only; the server checks that too.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Notice } from "@/components/ui/Notice";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { ago, overallLine, statusTone, type OpsCard, type Overview } from "@/lib/opsOverview";
import { CardDetail, CheckButton, type CheckState, Dot, IssueRow, PlansTable, ServiceCard } from "./OverviewParts";

const REFRESH_MS = 30_000;
const FLASH_MS = 900;
const TICK_MS = 1800;
const SKELETONS = 9;

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

/** Re-renders every second, for "checked 12 s ago". */
function useNow() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}

export function OperationsOverview() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState<string | null>(null); // a card's key, or "all"
  const [ticked, setTicked] = useState<string | null>(null);
  const [open, setOpen] = useState<OpsCard | null>(null);
  const [flashing, setFlashing] = useState<string[]>([]);
  const previous = useRef<Overview | null>(null);
  const now = useNow();

  const load = useCallback(async () => {
    try {
      const next = await apiFetch<Overview>("/ops/overview/", ctx());
      const before = previous.current;
      if (before) {
        const changed = next.cards.filter((c) => before.cards.find((b) => b.key === c.key)?.checked_at !== c.checked_at);
        if (changed.length) {
          setFlashing(changed.map((c) => c.key));
          window.setTimeout(() => setFlashing([]), FLASH_MS);
        }
      }
      previous.current = next;
      setData(next);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the overview");
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(load);
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, REFRESH_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") void load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [load]);

  async function check(service: string) {
    setChecking(service);
    try {
      await apiFetch("/ops/checks/run/", { method: "POST", ...ctx(), body: JSON.stringify(service === "all" ? {} : { service }) });
      await load();
      setTicked(service);
      window.setTimeout(() => setTicked((t) => (t === service ? null : t)), TICK_MS);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checks failed to run");
    } finally {
      setChecking(null);
    }
  }

  const button = (card: OpsCard, wide = false) => {
    const state: CheckState = checking === card.key ? "busy" : ticked === card.key ? "done" : "idle";
    return <CheckButton name={card.name} state={state} disabled={checking !== null} wide={wide} onCheck={() => void check(card.key)} />;
  };
  const shown = open ? data?.cards.find((c) => c.key === open.key) ?? open : null;
  const status = data?.status;
  const tone = statusTone(status?.overall ?? null);
  return (
    <div className="ops-overview">
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}

      <section className={`ops-bar ops-bar-${tone}`} aria-live="polite" key={status?.overall ?? "loading"}>
        <Dot status={status?.overall ?? null} live={status?.overall === "ok"} />
        <p>
          {status
            ? overallLine(status.overall, status.attention, status.deployment)
            : "Checking every service…"}
          {status ? <span className="ops-bar-checked"> · checked {ago(status.checked_at, now)}</span> : null}
          {status?.deployment.started_at ? <span className="ops-bar-checked"> · started {ago(status.deployment.started_at, now)}</span> : null}
        </p>
        <button type="button" className="btn ops-run" onClick={() => void check("all")} disabled={checking !== null}>
          <RefreshCw size={16} className={checking === "all" ? "ops-spin" : undefined} aria-hidden="true" />
          {checking === "all" ? "Checking…" : "Run checks now"}
        </button>
      </section>

      {data && data.issues.length ? (
        <section className="ops-section" aria-labelledby="ops-issues">
          <h2 id="ops-issues">Issues <span className="ops-count">{data.issues.length}</span></h2>
          <ul className="ops-issues">{data.issues.map((i) => <IssueRow key={i.key} issue={i} />)}</ul>
        </section>
      ) : data ? (
        <p className="ops-no-issues">No issues. Everything that is set up is working.</p>
      ) : null}

      <section className="ops-section" aria-labelledby="ops-services">
        <h2 id="ops-services">Services</h2>
        <div className="ops-cards">
          {data
            ? data.cards.map((c, i) => (
              <ServiceCard key={c.key} card={c} index={i} flash={flashing.includes(c.key)} now={now} check={button(c)} onOpen={() => setOpen(c)} />
            ))
            : Array.from({ length: SKELETONS }, (_, i) => <div key={i} className="ops-card ops-skeleton" aria-hidden="true" />)}
        </div>
      </section>

      {data ? (
        <section className="ops-section" aria-labelledby="ops-plans">
          <h2 id="ops-plans">Plans and costs</h2>
          <PlansTable plans={data.plans} />
        </section>
      ) : null}

      <Drawer open={open !== null} title={open?.name ?? ""} onClose={() => setOpen(null)}>
        {shown ? <CardDetail card={shown} now={now} check={button(shown, true)} /> : null}
      </Drawer>
    </div>
  );
}
