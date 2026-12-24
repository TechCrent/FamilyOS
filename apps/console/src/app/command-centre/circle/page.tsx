"use client";

/** Circle home: the wider family at a glance. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { circle } from "./lib";

type Home = { requests_waiting: number; people: number; needs_details: number; never_signed_in: number; devices_waiting: number; shared: number };

export default function CircleHome() {
  const [data, setData] = useState<Home | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    circle<Home>("/").then(setData).catch((e: Error) => setError(e.message));
  }, []);
  const tiles: [string, number | undefined, string, string][] = [
    ["Requests", data?.requests_waiting, "/command-centre/circle/requests", "Invites and removals waiting for you"],
    ["In the circle", data?.people, "/command-centre/circle/people", "People with a Family Circle account"],
    ["Need details", data?.needs_details, "/command-centre/circle/people", "No member type or family connection yet"],
    ["Never signed in", data?.never_signed_in, "/command-centre/circle/people", "Invited, but haven't used their code"],
    ["Phones waiting", data?.devices_waiting, "/command-centre/circle/security", "New phones waiting for approval"],
    ["Things shared", data?.shared, "/command-centre/circle/shared", "Currently shared with the circle"],
  ];
  return (
    <div>
      <PageHeader title="Family Circle" intro="The wider family: relatives, in-laws, friends of the family, business partners, workers and professionals who use Family Circle. Managed apart from the family, so the two never mix." />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {!data && !error ? <LoadState label="Loading the circle" /> : null}
      {data ? (
        <div className="stat-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 12 }}>
          {tiles.map(([label, n, href, note]) => (
            <Link key={label} href={href} className="section-card" style={{ padding: 16, textDecoration: "none", color: "inherit" }}>
              <div className="muted small">{label}</div>
              <div style={{ fontSize: 28, fontWeight: 600 }}>{n ?? 0}</div>
              <div className="muted small">{note}</div>
            </Link>
          ))}
        </div>
      ) : null}
    </div>
  );
}
