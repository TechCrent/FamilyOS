"use client";

/**
 * The administrator view's person filters.
 *
 * - A global filter ("Show records for") under the navigation. Every tab follows it.
 * - Each tab can choose its own people. Choosing someone different in a tab clears the
 *   global filter, and that tab keeps its own choice.
 * - "Everyone" is an explicit choice: no person filter, and rows say whose they are.
 */
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { PersonPicker, useMembers } from "./PersonPicker";

const STORAGE_KEY = "fos.console.viewing-for";

type GlobalPeople = { people: string[]; setPeople: (next: string[]) => void };

const GlobalPeopleContext = createContext<GlobalPeople | null>(null);

function sameSet(a: string[], b: string[]) {
  return a.length === b.length && a.every((x) => b.includes(x));
}

export function PeopleFilterProvider({ children }: { children: ReactNode }) {
  const [people, setPeopleState] = useState<string[]>([]);
  // Remembered for this browser session only; it's a convenience, not a setting.
  useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY);
      if (saved) setPeopleState(JSON.parse(saved));
    } catch {
      /* storage unavailable: start with everyone */
    }
  }, []);
  const setPeople = useCallback((next: string[]) => {
    setPeopleState(next);
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      /* storage unavailable: the choice lasts until the page reloads */
    }
  }, []);
  const value = useMemo(() => ({ people, setPeople }), [people, setPeople]);
  return <GlobalPeopleContext.Provider value={value}>{children}</GlobalPeopleContext.Provider>;
}

export function useGlobalPeople(): GlobalPeople {
  const value = useContext(GlobalPeopleContext);
  return value ?? { people: [], setPeople: () => undefined };
}

/**
 * A tab's people filter. It follows the global filter until the tab chooses differently;
 * choosing someone different here clears the global filter.
 */
export function usePeopleFilter(): [string[], (next: string[]) => void] {
  const global = useGlobalPeople();
  const [local, setLocal] = useState<string[] | null>(null); // null: follow the global filter
  const lastGlobal = useRef(global.people);
  useEffect(() => {
    // A new global choice takes over every tab again.
    if (!sameSet(lastGlobal.current, global.people)) {
      lastGlobal.current = global.people;
      setLocal(null);
    }
  }, [global.people]);
  const value = local ?? global.people;
  const set = useCallback(
    (next: string[]) => {
      if (global.people.length && !sameSet(next, global.people)) {
        lastGlobal.current = [];
        global.setPeople([]);
      }
      setLocal(next);
    },
    [global],
  );
  return [value, set];
}

/** A people field with an explicit "Everyone" choice. Everyone means no person filter. */
export function PeopleField({
  label = "People",
  value,
  onChange,
  includeDeceased,
}: {
  label?: string;
  value: string[];
  onChange: (next: string[]) => void;
  includeDeceased?: boolean;
}) {
  return (
    <div className="people-field">
      <PersonPicker label={label} multiple valueKey="person_id" includeDeceased={includeDeceased} value={value} onChange={onChange} />
      <button
        type="button"
        className="people-everyone"
        aria-pressed={value.length === 0}
        onClick={() => onChange([])}
        title="Show everyone's records, each marked with whose it is"
      >
        Everyone
      </button>
    </div>
  );
}

const OPEN_KEY = "fos.console.records-for-open";

/**
 * "Show records for": the global filter, under the navigation.
 * Collapsed it shows who is chosen; opened it shows the picker. Every tab follows it until a
 * tab chooses someone else.
 */
export function RecordsForPanel() {
  const { people, setPeople } = useGlobalPeople();
  const { members } = useMembers();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  useEffect(() => {
    try {
      setOpen(window.localStorage.getItem(OPEN_KEY) === "1");
    } catch {
      /* storage unavailable: start collapsed */
    }
  }, []);
  const toggle = () => {
    setOpen((was) => {
      try {
        window.localStorage.setItem(OPEN_KEY, was ? "0" : "1");
      } catch {
        /* storage unavailable: the choice lasts until the page reloads */
      }
      return !was;
    });
  };
  const names = people.map((id) => members.find((m) => m.person_id === id)?.display_name || "Someone");
  const summary = !names.length ? "Everyone" : names.length <= 2 ? names.join(", ") : `${names[0]} and ${names.length - 1} more`;
  return (
    <section className={people.length ? "records-for is-set" : "records-for"} aria-label="Show records for">
      <button type="button" className="records-for-toggle" aria-expanded={open} aria-controls={panelId} onClick={toggle}>
        <span className="records-for-text">
          <span className="records-for-label">Show records for</span>
          <span className="records-for-value">{summary}</span>
        </span>
        <ChevronDown size={14} aria-hidden="true" className="records-for-chevron" />
      </button>
      {open ? (
        <div className="records-for-body" id={panelId}>
          <PeopleField label="People" value={people} onChange={setPeople} />
          <p className="muted small records-for-note">
            {people.length
              ? "Every tab shows only these people. Choosing someone else in a tab clears this."
              : "Every tab shows everyone. Choose people to see every tab for them."}
          </p>
        </div>
      ) : null}
    </section>
  );
}
