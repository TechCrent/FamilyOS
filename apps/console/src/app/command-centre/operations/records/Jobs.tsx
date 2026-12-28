"use client";

/** Background jobs: the ones that need attention first, the rest folded away. Pressing one shows its latest runs. */
import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Status } from "@/components/ui/Status";
import { apiFetch } from "@/lib/api";
import { labelFor, statusTone } from "@/lib/format";
import { ago } from "@/lib/opsOverview";
import { jobLine, jobWord, needsAttention, type Job, type JobRun } from "@/lib/opsRecords";
import { ctx, List, Row, Section } from "./shared";

const TONE = { failed: "danger", never: "warning", late: "warning", waiting: "neutral", ok: "success" } as const;
const SHOWN_RUNS = 30;

function JobRow({ job, onOpen }: { job: Job; onOpen: () => void }) {
  return (
    <li>
      <button type="button" className="ops-job" onClick={onOpen} aria-label={`${job.name}: ${jobWord(job.state)}. Latest runs`}>
        <span><strong>{job.name}</strong><span className="muted small block">{jobLine(job)}</span></span>
        <span className="cluster"><Status tone={TONE[job.state]}>{jobWord(job.state)}</Status><ChevronRight size={18} aria-hidden="true" /></span>
      </button>
    </li>
  );
}

export function Jobs({ jobs }: { jobs: Job[] }) {
  const [open, setOpen] = useState<Job | null>(null);
  const [runs, setRuns] = useState<JobRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const attention = jobs.filter(needsAttention);
  const rest = jobs.filter((j) => !needsAttention(j));

  function show(job: Job) {
    setOpen(job);
    setRuns(null);
    setError(null);
    apiFetch<JobRun[]>(`/ops/jobs/?task=${encodeURIComponent(job.task)}`, ctx())
      .then(setRuns)
      .catch((err: Error) => setError(err.message));
  }

  return (
    <Section title="Background jobs" intro="Work the server does by itself, such as reminders and sending emails.">
      {attention.length ? <ul className="plain-list">{attention.map((j) => <JobRow key={j.task} job={j} onOpen={() => show(j)} />)}</ul> : null}
      <details className="ops-more" open={!attention.length}>
        <summary>{rest.length} with no problems</summary>
        <ul className="plain-list">{rest.map((j) => <JobRow key={j.task} job={j} onOpen={() => show(j)} />)}</ul>
      </details>
      <Drawer open={open !== null} title={open?.name ?? ""} onClose={() => setOpen(null)}>
        {open ? <p className="muted small">{jobLine(open)}</p> : null}
        {error ? <p className="notice notice-error" role="alert">{error}</p> : runs === null ? <p className="muted small">Loading…</p> : (
          <List empty="It hasn't run yet.">
            {runs.slice(0, SHOWN_RUNS).map((run) => (
              <Row key={run.id} title={ago(run.started_at)} lines={[run.error]}
                side={<Status tone={run.status === "succeeded" ? "success" : statusTone(run.status)}>{run.status === "succeeded" ? "Worked" : labelFor(run.status)}</Status>} />
            ))}
          </List>
        )}
      </Drawer>
    </Section>
  );
}
