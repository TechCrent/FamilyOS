"use client";

import { PersonPhoto } from "@/components/PersonPhoto";
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { RECORDS_CHANGED } from "@/lib/recordsChanged";
import { api, errorMessage } from "@/lib/useApi";

export type FamilyMember = {
  person_id: string;
  membership_id: string;
  display_name: string;
  username: string | null;
  has_account: boolean;
  is_deceased: boolean;
  status: string;
  branch: string | null;
  has_photo?: boolean;
};

type MembersState = { members: FamilyMember[]; error: string | null; loading: boolean; ensure: () => void; reload: () => void };

const MembersContext = createContext<MembersState | null>(null);

/**
 * Family members for pickers, loaded once per shell on first use.
 * The list is the same directory the Family page shows this person; it grants nothing.
 */
export function MembersProvider({ children }: { children: ReactNode }) {
  const [members, setMembers] = useState<FamilyMember[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const started = useRef(false);

  const load = useCallback(() => {
    started.current = true;
    setLoading(true);
    api<FamilyMember[]>("/families/members/?with_generation=false")
      .then((rows) => {
        // Keep the deceased for genealogy pickers; pending, suspended and archived people are never offered.
        setMembers(rows.filter((row) => row.status === "active" || row.status === "deceased" || row.is_deceased));
        setError(null);
      })
      .catch((failure) => setError(errorMessage(failure, "The family list could not be loaded.")))
      .finally(() => setLoading(false));
  }, []);

  const ensure = useCallback(() => {
    if (!started.current) load();
  }, [load]);

  // One failed load (the server restarting, a dropped connection) must not leave every
  // picker on the fallback for the rest of the session: try again on our own a few times,
  // and whenever the window regains focus or the connection comes back.
  const attempts = useRef(0);
  useEffect(() => {
    if (!error || loading) return;
    if (attempts.current >= 4) return;
    const wait = [1500, 4000, 10000, 20000][attempts.current];
    attempts.current += 1;
    const timer = window.setTimeout(load, wait);
    return () => window.clearTimeout(timer);
  }, [error, loading, load]);
  useEffect(() => {
    if (!error) {
      attempts.current = 0;
      return;
    }
    const again = () => load();
    window.addEventListener("focus", again);
    window.addEventListener("online", again);
    return () => {
      window.removeEventListener("focus", again);
      window.removeEventListener("online", again);
    };
  }, [error, load]);

  // Someone FamilyAI just added can be chosen at once.
  useEffect(() => {
    const again = () => { if (started.current) load(); };
    window.addEventListener(RECORDS_CHANGED, again);
    return () => window.removeEventListener(RECORDS_CHANGED, again);
  }, [load]);

  const value = useMemo(() => ({ members, error, loading, ensure, reload: load }), [members, error, loading, ensure, load]);
  return <MembersContext.Provider value={value}>{children}</MembersContext.Provider>;
}

/** Members for a picker. Starts the load on first use. */
export function useMembers(): MembersState {
  const state = useContext(MembersContext);
  if (!state) throw new Error("useMembers needs MembersProvider (mounted by AppShell).");
  const { ensure } = state;
  useEffect(() => ensure(), [ensure]);
  return state;
}

type ValueKey = "username" | "person_id";

type CommonProps = {
  label: string;
  /** "username" lists only people with an account; "person_id" lists everyone. */
  valueKey?: ValueKey;
  /** Include people marked deceased (genealogy, records). Off for assignment. */
  includeDeceased?: boolean;
  required?: boolean;
  help?: string;
  error?: string | null;
  exclude?: string[];
  /** People who are already there (same keys as the value). Shown greyed, "Already added", and cannot be chosen. */
  taken?: string[];
  name?: string;
  /** People outside the family list who may be chosen here too, e.g. Circle people linked to a fund. */
  extra?: FamilyMember[];
};

type SingleProps = CommonProps & { multiple?: false; value: string; onChange: (value: string) => void };
type MultiProps = CommonProps & { multiple: true; value: string[]; onChange: (value: string[]) => void };

/**
 * Choose family members by name. Keyboard: type to filter, arrows to move, Enter to choose,
 * Backspace on an empty field removes the last chosen person.
 * If the family list fails, falls back to a labelled text field and says so (Part F.7).
 */
export function PersonPicker(props: SingleProps | MultiProps) {
  const { label, valueKey = "username", includeDeceased = false, required, help, error, exclude = [], taken = [], name, extra } = props;
  const { members, error: loadError, loading, reload } = useMembers();
  const id = useId();
  const listId = `${id}-list`;
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  const singleValue = props.multiple ? null : props.value;
  const multiValue = props.multiple ? props.value : null;
  const chosen = useMemo(() => multiValue ?? (singleValue ? [singleValue] : []), [multiValue, singleValue]);
  const keyOf = useCallback((m: FamilyMember) => (valueKey === "username" ? m.username || "" : m.person_id), [valueKey]);
  const eligible = useMemo(
    () =>
      [...members, ...(extra || [])].filter(
        (m) =>
          (includeDeceased ? true : m.status === "active" && !m.is_deceased) &&
          keyOf(m) &&
          (valueKey !== "username" || m.has_account),
      ),
    [members, extra, includeDeceased, keyOf, valueKey],
  );
  const byKey = useMemo(() => new Map(eligible.map((m) => [keyOf(m), m])), [eligible, keyOf]);
  const options = useMemo(() => {
    const q = query.trim().toLowerCase();
    return eligible
      .filter((m) => !chosen.includes(keyOf(m)) && !exclude.includes(keyOf(m)))
      .filter((m) => !q || m.display_name.toLowerCase().includes(q) || (m.username || "").toLowerCase().includes(q))
      .slice(0, 50);
  }, [eligible, query, chosen, exclude, keyOf]);

  function choose(member: FamilyMember) {
    const key = keyOf(member);
    if (taken.includes(key)) return;
    if (props.multiple) props.onChange([...props.value, key]);
    else props.onChange(key);
    setQuery("");
    setActive(0);
    // Close the suggestions after a choice so they never cover the form's own buttons.
    // Typing, a click in the field, or ArrowDown brings them back for the next person.
    setOpen(false);
    // Single choice replaces the field with a chip, so focus its remove button rather than lose focus.
    if (props.multiple) inputRef.current?.focus();
    else window.requestAnimationFrame(() => boxRef.current?.querySelector<HTMLButtonElement>(".person-chip button")?.focus());
  }

  function remove(key: string) {
    if (props.multiple) props.onChange(props.value.filter((v) => v !== key));
    else props.onChange("");
    // In single mode the field comes back once the choice is removed.
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }

  const describedBy = [help ? `${id}-help` : null, error ? `${id}-error` : null].filter(Boolean).join(" ") || undefined;

  // Fallback: the list could not load. Never leave the person without a way to finish.
  if (loadError && !members.length) {
    const text = props.multiple ? props.value.join(", ") : props.value;
    return (
      <label className="ui-field" htmlFor={id}>
        {label}{required ? " (required)" : ""}
        <input
          id={id}
          name={name}
          value={text}
          required={required}
          aria-describedby={`${id}-fallback`}
          onChange={(event) => {
            const raw = event.target.value;
            if (props.multiple) props.onChange(raw.split(",").map((v) => v.trim()).filter(Boolean));
            else props.onChange(raw.trim());
          }}
        />
        <span className="muted small" id={`${id}-fallback`}>
          The family list could not be loaded, so type {valueKey === "username" ? "usernames" : "IDs"}{props.multiple ? ", separated by commas" : ""}.{" "}
          <button type="button" className="link-button" onClick={reload} disabled={loading}>
            {loading ? "Trying again…" : "Try again"}
          </button>
        </span>
        {error ? <span className="ui-error" id={`${id}-error`}>{error}</span> : null}
      </label>
    );
  }

  const showInput = props.multiple || chosen.length === 0;

  return (
    <div className="ui-field person-picker">
      <label htmlFor={id}>{label}{required ? " (required)" : ""}</label>
      <div ref={boxRef} className="person-picker-box" onClick={() => inputRef.current?.focus()}>
        {chosen.map((key) => {
          const member = byKey.get(key);
          return (
            <span className="person-chip" key={key}>
              {member?.display_name || key}
              <button type="button" aria-label={`Remove ${member?.display_name || key}`} onClick={() => remove(key)}>
                <X size={14} aria-hidden="true" />
              </button>
            </span>
          );
        })}
        {showInput ? (
          <input
            ref={inputRef}
            id={id}
            name={name}
            role="combobox"
            aria-expanded={open && options.length > 0}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={open && options[active] ? `${id}-opt-${active}` : undefined}
            aria-describedby={describedBy}
            aria-invalid={error ? true : undefined}
            autoComplete="off"
            placeholder={loading ? "Loading the family list" : "Type a name"}
            value={query}
            onFocus={() => setOpen(true)}
            onClick={() => setOpen(true)}
            onBlur={() =>
              // Close only if focus really left. A brief flicker (a dialog settling) must not
              // close the list after the person has finished typing.
              window.setTimeout(() => {
                if (document.activeElement !== inputRef.current) setOpen(false);
              }, 120)
            }
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
              setOpen(true);
            }}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setOpen(true);
                setActive((i) => Math.min(i + 1, Math.max(options.length - 1, 0)));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActive((i) => Math.max(i - 1, 0));
              } else if (event.key === "Enter") {
                // With a name typed, Enter means "choose", never "submit the form", even if
                // the family list is still loading or nothing matches yet.
                if (query.trim() || (open && options[active])) event.preventDefault();
                if (open && options[active]) choose(options[active]);
              } else if (event.key === "Escape" && open) {
                event.stopPropagation();
                setOpen(false);
              } else if (event.key === "Backspace" && !query && chosen.length) {
                remove(chosen[chosen.length - 1]);
              }
            }}
          />
        ) : null}
      </div>
      {open && showInput && options.length > 0 ? (
        <ul className="person-picker-list" role="listbox" id={listId} aria-label={label}>
          {options.map((member, index) => (
            <li
              key={member.person_id}
              id={`${id}-opt-${index}`}
              role="option"
              aria-selected={index === active}
              aria-disabled={taken.includes(keyOf(member)) ? true : undefined}
              className={taken.includes(keyOf(member)) ? "person-option-taken" : undefined}
              style={taken.includes(keyOf(member)) ? { opacity: 0.55, cursor: "not-allowed", transition: "opacity var(--fast) var(--ease)" } : undefined}
              onMouseDown={(event) => {
                event.preventDefault();
                choose(member);
              }}
              onMouseEnter={() => setActive(index)}
            >
              <span>{member.has_photo ? <PersonPhoto personId={member.person_id} size={22} /> : null}{member.display_name}</span>
              {taken.includes(keyOf(member)) ? <span className="muted small">Already added</span> : member.branch ? <span className="muted small">{member.branch}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {open && showInput && !loading && query && options.length === 0 ? (
        <span className="muted small" role="status">No one in the family matches “{query}”.</span>
      ) : null}
      {help ? <span className="muted small" id={`${id}-help`}>{help}</span> : null}
      {error ? <span className="ui-error" id={`${id}-error`}>{error}</span> : null}
    </div>
  );
}
