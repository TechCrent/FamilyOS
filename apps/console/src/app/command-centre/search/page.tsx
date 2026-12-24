"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Search as SearchIcon } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { DEPARTMENT_LABELS, DEPARTMENT_ROUTES } from "@/components/shell/navigation";
import { ErrorText } from "@/components/ui/ErrorText";
import { PageHeader } from "@/components/ui/PageHeader";
import { Select } from "@/components/ui/Select";
import { Notice } from "@/components/ui/Notice";

/** When the record last changed (Batch 15, G6). */
const CHANGED = [
  { id: "", label: "Any time" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
  { id: "year", label: "This year" },
];

type SearchResult = {
  department: string;
  object_type: string;
  object_id: string;
  title: string;
  snippet: string;
};

export default function SearchPage() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const asked = params.get("q") || "";
  const area = params.get("department") || "";
  const changed = params.get("changed") || "";
  const [query, setQuery] = useState(asked);
  const [corrected, setCorrected] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState<string | null>(null);

  // The query lives in the address, so Back and refresh return to the same results.
  useEffect(() => {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!asked.trim() || !token || !familyGroupId) return;
    let live = true;
    const q = new URLSearchParams({ q: asked });
    if (area) q.set("department", area);
    if (changed) q.set("changed", changed);
    apiFetch<{ results: SearchResult[]; corrected_query?: string | null }>(`/search/?${q.toString()}`, { token, familyGroupId })
      .then((data) => {
        if (!live) return;
        setError(null);
        setResults(data.results);
        setCorrected(data.corrected_query || null);
        setSearched(asked);
      })
      .catch((err: Error) => live && setError(err.message || "Search failed"));
    return () => {
      live = false;
    };
  }, [asked, area, changed]);

  /** The query and filters live in the address, so Back and refresh return to the same results. */
  function go(next: { q?: string; department?: string; changed?: string }) {
    const q = new URLSearchParams();
    const words = (next.q ?? asked).trim();
    if (words) q.set("q", words);
    const dept = next.department ?? area;
    if (dept) q.set("department", dept);
    const when = next.changed ?? changed;
    if (when) q.set("changed", when);
    const s = q.toString();
    router.push(s ? `${pathname}?${s}` : pathname, { scroll: false });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    go({ q: query });
  }

  async function clearHistory() {
    const token = getToken();
    if (!token) return;
    try {
      await apiFetch("/search/history/", { method: "DELETE", token, familyGroupId: getFamilyGroupId() });
      setNotice("Search history cleared. It's also cleared when you sign out.");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const groups = new Map<string, SearchResult[]>();
  for (const r of results) groups.set(r.department, [...(groups.get(r.department) || []), r]);

  return (
    <div className="search-page">
      <PageHeader
        title="Search"
        action={<button className="ui-btn secondary" type="button" onClick={() => void clearHistory()}>Clear search history</button>}
        note="Search covers only records you are allowed to see. Restricted records never show through titles, snippets or counts." />
      <form onSubmit={onSubmit} className="search-box" role="search">
        <SearchIcon size={20} aria-hidden="true" />
        <input
          aria-label="Search records you can see"
          placeholder="People, tasks, documents, properties…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          autoFocus
        />
        <button className="ui-btn" type="submit" disabled={!query.trim()}>Search</button>
      </form>
      <div className="filters">
        <Select label="Area" value={area} onChange={(e) => go({ department: e.target.value })}>
          <option value="">Every area</option>
          {Object.entries(DEPARTMENT_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
        </Select>
        <Select label="Changed" value={changed} onChange={(e) => go({ changed: e.target.value })}>
          {CHANGED.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </Select>
      </div>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      {searched !== null ? (
        <p className="muted small search-count">
          {corrected && results.length ? `Showing results for “${corrected}”. ` : ""}
          {results.length ? `${results.length} ${results.length === 1 ? "result" : "results"} for “${searched}”` : `Nothing you can see matches “${searched}”.`}
        </p>
      ) : null}

      {[...groups.entries()].map(([dept, rows]) => (
        <section key={dept} className="search-group" aria-label={DEPARTMENT_LABELS[dept] || "Other"}>
          <h2 className="search-group-title">{DEPARTMENT_LABELS[dept] || "Other"}</h2>
          <ul className="search-list">
            {rows.map((item) => {
              const href = item.object_type === "Person" ? `/command-centre/members?id=${item.object_id}` : DEPARTMENT_ROUTES[item.department];
              const body = (
                <>
                  <span className="search-title">{item.title}</span>
                  {item.snippet ? <span className="search-snippet">{item.snippet}</span> : null}
                </>
              );
              return (
                <li key={`${item.department}-${item.object_type}-${item.object_id}`}>
                  {href ? (
                    <Link href={href} className="search-row">
                      <span className="search-main">{body}</span>
                      <span className="search-go">
                        {item.object_type === "Person" ? "Open profile" : `Open ${DEPARTMENT_LABELS[item.department] || "department"}`}
                        <ArrowRight size={14} aria-hidden="true" />
                      </span>
                    </Link>
                  ) : (
                    <div className="search-row static">
                      <span className="search-main">{body}</span>
                      <span className="search-go muted">No link for this kind of record</span>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
