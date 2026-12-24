"use client";

import { useEffect, useMemo, useState } from "react";
import { ChevronDown, CirclePlay } from "lucide-react";
import { PageHeader } from "@/components/ui/PageHeader";
import { TextField } from "@/components/ui/TextField";
import { useTour } from "@/components/tour/TourProvider";
import { CIRCLE_ITEMS, NAV_ITEMS, type NavItem } from "@/components/shell/navigation";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { searchGuides, visibleAreas, type Guide } from "@/lib/tour/engine";
import { CIRCLE_GUIDES, GUIDES } from "@/lib/tour/guides";
import { AREA_TOURS, TUTORIAL_ROUTE } from "@/lib/tour/steps";

type Area = { href: string; label: string; summary: string; icon: NavItem["icon"]; guides: Guide[] };
const OPEN_KEY = "fos.tour.open";

const areasOf = (items: NavItem[], guides: Record<string, Guide[]>): Area[] =>
  items.filter((item) => guides[item.href]).map((item) => ({
    href: item.href, label: item.label, icon: item.icon, summary: AREA_TOURS[item.href]?.summary || "", guides: guides[item.href],
  }));

function GuideButton({ guide, meta, onRun }: { guide: Guide; meta?: string; onRun: (guide: Guide) => void }) {
  return (
    <button type="button" className="tour-guide" onClick={() => onRun(guide)}>
      <CirclePlay size={18} aria-hidden="true" />
      <span>{guide.title}{meta ? <small>{meta}</small> : null}</span>
    </button>
  );
}

function Areas({ title, areas, open, onToggle, onRun }: { title: string; areas: Area[]; open: string | null; onToggle: (href: string) => void; onRun: (guide: Guide) => void }) {
  if (areas.length === 0) return null;
  return (
    <section className="tour-section" aria-label={title}>
      <h2>{title}</h2>
      <ul className="tour-areas">
        {areas.map((area, i) => {
          const Icon = area.icon;
          const isOpen = open === area.href;
          const id = `tour-${area.href.replace(/\W+/g, "-")}`;
          return (
            <li key={area.href} className={isOpen ? "open" : undefined} style={{ ["--i" as string]: i }}>
              <button type="button" className="tour-area" onClick={() => onToggle(area.href)} aria-expanded={isOpen} aria-controls={id}>
                <span className="tour-area-icon" aria-hidden="true"><Icon size={18} /></span>
                <span className="tour-area-text">
                  <strong>{area.label}</strong>
                  <span>{area.summary}</span>
                </span>
                <ChevronDown size={16} aria-hidden="true" className="tour-area-go" />
              </button>
              {isOpen ? <div className="tour-guides" id={id}>{area.guides.map((guide) => <GuideButton key={guide.id} guide={guide} onRun={onRun} />)}</div> : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function TutorialPage() {
  const tour = useTour();
  const [who, setWho] = useState<{ isOperator: boolean; isHolder: boolean } | null>(null);
  const [query, setQuery] = useState("");
  // The open area is remembered, so ending a guide comes back to it.
  const [open, setOpen] = useState<string | null>(() => (typeof window === "undefined" ? null : window.sessionStorage.getItem(OPEN_KEY)));

  useEffect(() => {
    apiFetch<{ is_technical_operator?: boolean; is_console_holder?: boolean }>("/auth/session/", { token: getToken(), familyGroupId: getFamilyGroupId() })
      .then((s) => setWho({ isOperator: Boolean(s.is_technical_operator), isHolder: Boolean(s.is_console_holder) }))
      .catch(() => setWho({ isOperator: false, isHolder: false }));
  }, []);

  // The same rule the menu uses, so the tutorial never offers an area the person can't open.
  const family = useMemo(() => (who ? areasOf(visibleAreas(NAV_ITEMS, who), GUIDES) : []), [who]);
  const circle = useMemo(() => (who ? areasOf(visibleAreas(CIRCLE_ITEMS, who), CIRCLE_GUIDES) : []), [who]);
  const found = useMemo(() => searchGuides([...family, ...circle], query), [family, circle, query]);

  const run = (guide: Guide) => tour.start(guide.steps, { returnTo: TUTORIAL_ROUTE });
  function toggle(href: string) {
    const next = open === href ? null : href;
    setOpen(next);
    try {
      window.sessionStorage.setItem(OPEN_KEY, next || "");
    } catch {
      // Storage unavailable: it just won't be remembered.
    }
  }

  return (
    <div className="tour-page">
      <PageHeader title="Tutorial" intro="Choose something to do and see exactly where to click. Nothing is saved or sent unless you click the last button yourself." />
      {who === null ? <p className="muted">Loading</p> : (
        <>
          <div className="tour-search">
            <TextField label="What do you want to do?" name="tour-search" type="search" placeholder="Try “add a person” or “pay”" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          {query.trim() ? (
            found.length ? (
              <div className="tour-found">{found.map(({ area, guide }) => <GuideButton key={`${area.href}.${guide.id}`} guide={guide} meta={area.label} onRun={run} />)}</div>
            ) : <p className="empty-line">Nothing matches. Try another word.</p>
          ) : (
            <>
              <Areas title="Family" areas={family} open={open} onToggle={toggle} onRun={run} />
              <Areas title="Family Circle" areas={circle} open={open} onToggle={toggle} onRun={run} />
            </>
          )}
        </>
      )}
    </div>
  );
}
