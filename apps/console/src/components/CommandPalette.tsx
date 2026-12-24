"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { Command, CornerDownLeft, FileText, History, Pin, Search as SearchIcon, Sparkles, type LucideIcon } from "lucide-react";
import { fetchNav, pageFor, type NavRow } from "@/lib/navigation";
import { AssistantAnswer, AssistantTag, useAssistantStatus, type AnswerPart, type AnswerSource, type AnswerSuggestion } from "./AssistantAnswer";
import { DEPARTMENT_LABELS, DEPARTMENT_ROUTES, NAV_COMMANDS } from "./shell/navigation";

type Command = {
  id: string;
  code: string;
  title: string;
  description: string;
  department: string;
  risk_classification: string;
  operation_interface?: string;
  note: string;
};

type AssistResponse = {
  mode: string;
  answer: string;
  execution_performed: boolean;
  recommended_commands: Command[];
};

type AskResponse = {
  id: string;
  messages: { role: string; parts: AnswerPart[]; sources: AnswerSource[]; suggestions: AnswerSuggestion[]; checked?: string[]; offer?: string; cards?: unknown[]; tasks?: unknown[]; job?: unknown }[];
};

type Row =
  | { kind: "destination"; id: string; title: string; href: string }
  | { kind: "command"; id: string; command: Command }
  // A pinned, recently opened or found record or area (Batch 10.5): opens its page.
  | { kind: "record"; id: string; title: string; href: string; group: "Pinned" | "Recently opened" | "Records"; sub?: string };

type Found = { department: string; object_type: string; object_id: string; title: string; snippet: string };

export function CommandPalette({
  open,
  onClose,
  destinations,
}: {
  open: boolean;
  onClose: () => void;
  destinations: { href: string; label: string; icon?: LucideIcon }[];
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [commands, setCommands] = useState<Command[]>([]);
  const [assist, setAssist] = useState<AssistResponse | null>(null);
  const [answer, setAnswer] = useState<AskResponse["messages"][number] | null>(null);
  const [asking, setAsking] = useState(false);
  const [conversation, setConversation] = useState<string | null>(null);
  const assistant = useAssistantStatus(open);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [pins, setPins] = useState<NavRow[]>([]);
  const [recent, setRecent] = useState<NavRow[]>([]);
  const [found, setFound] = useState<Found[]>([]);
  const restoreRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const rows = useMemo<Row[]>(() => {
    const needle = query.trim().toLowerCase();
    const places = destinations
      .filter((item) => !needle || item.label.toLowerCase().includes(needle))
      .map((item) => ({ kind: "destination" as const, id: item.href, title: item.label, href: item.href }));
    const cmds = commands.map((command) => ({ kind: "command" as const, id: command.id, command }));
    const asRecord = (r: NavRow, group: "Pinned" | "Recently opened") => {
      const href = pageFor(r);
      return href ? [{ kind: "record" as const, id: `${group}:${r.kind || "record"}:${r.id}`, title: r.title, href, group, sub: r.kind_label }] : [];
    };
    // Before you type: your pins and what you opened last. As you type: records too.
    const saved = needle ? [] : [...pins.flatMap((r) => asRecord(r, "Pinned")), ...recent.slice(0, 8).flatMap((r) => asRecord(r, "Recently opened"))];
    const records = (needle.length >= 2 ? found : []).flatMap((r) => {
      const href = pageFor({ kind: "record", type: r.object_type, id: r.object_id });
      return href ? [{ kind: "record" as const, id: `Records:${r.object_type}:${r.object_id}`, title: r.title, href, group: "Records" as const, sub: r.snippet }] : [];
    }).slice(0, 8);
    return [...saved, ...places, ...records, ...cmds];
  }, [commands, destinations, query, pins, recent, found]);

  useEffect(() => {
    if (!open) return;
    fetchNav<NavRow[]>("pins/").then(setPins).catch(() => setPins([]));
    fetchNav<NavRow[]>("recent/").then(setRecent).catch(() => setRecent([]));
  }, [open]);

  useEffect(() => {
    const q = query.trim();
    if (!open || q.length < 2) return;
    let live = true;
    const t = window.setTimeout(() => {
      apiFetch<{ results: Found[] }>(`/search/?q=${encodeURIComponent(q)}`, { familyGroupId: getFamilyGroupId() })
        .then((r) => live && setFound(r.results || []))
        .catch(() => live && setFound([]));
    }, 250);
    return () => { live = false; window.clearTimeout(t); };
  }, [open, query]);

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setActive(0);
    const focusTimer = window.setTimeout(() => inputRef.current?.focus(), 0);
    return () => {
      window.clearTimeout(focusTimer);
      restoreRef.current?.focus();
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token || !familyGroupId) {
      setError("Sign in with a family context to discover commands.");
      return;
    }
    const q = query ? `?q=${encodeURIComponent(query)}` : "";
    apiFetch<Command[]>(`/commands/discover/${q}`, { token, familyGroupId })
      .then(setCommands)
      .catch((err: Error) => setError(err.message));
  }, [open, query]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  function go(href: string) {
    onClose();
    router.push(href);
  }

  /** The assistant (Batch 11): answers from records the console may see; what it prepares opens on its page. "Coming soon" until set up. */
  async function askAssist() {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token || !familyGroupId || !query.trim() || !assistant?.available) return;
    setError(null);
    setAssist(null);
    setAsking(true);
    try {
      const response = await apiFetch<AskResponse>("/assistant/ask/", {
        method: "POST",
        token,
        familyGroupId,
        body: JSON.stringify({ question: query }),
      });
      const last = response.messages[response.messages.length - 1];
      if (last?.cards?.length || last?.tasks?.length || last?.job) { // something to confirm or start: shown in full
        go(`/command-centre/ask?id=${response.id}`);
        return;
      }
      setAnswer(last || null);
      setConversation(response.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The assistant couldn't answer");
    } finally {
      setAsking(false);
    }
  }

  async function selectCommand(command: Command) {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token || !familyGroupId) return;
    await apiFetch(`/commands/${command.code}/preview/`, { token, familyGroupId });
    if (command.operation_interface === "navigation") {
      const target = NAV_COMMANDS[command.code] || DEPARTMENT_ROUTES[command.department];
      if (target) {
        go(target);
        return;
      }
    }
    const department = DEPARTMENT_ROUTES[command.department];
    setAssist({
      mode: "assist_only",
      answer: department
        ? "This command is discoverable. Execution stays in the department. The assistant cannot run it."
        : "This command is discoverable. The assistant cannot run it.",
      execution_performed: false,
      recommended_commands: [command],
    });
  }

  function choose(row: Row) {
    if (row.kind === "destination" || row.kind === "record") go(row.href);
    else void selectCommand(row.command);
  }

  if (!open) return null;

  const places = rows.filter((r) => r.kind === "destination");
  const commandRows = rows.filter((r) => r.kind === "command");
  const recordGroups = (["Pinned", "Recently opened", "Records"] as const).map((g) => [g, rows.filter((r) => r.kind === "record" && r.group === g)] as const);

  function row(r: Row) {
    const index = rows.indexOf(r);
    const selected = index === active;
    if (r.kind === "record") {
      const Icon = r.group === "Pinned" ? Pin : r.group === "Recently opened" ? History : FileText;
      return (
        <li key={r.id} id={`palette-${r.id}`} role="option" aria-selected={selected}>
          <button type="button" className="palette-row" onMouseEnter={() => setActive(index)} onClick={() => choose(r)}>
            <span className="palette-icon" aria-hidden="true"><Icon size={16} /></span>
            <span className="palette-text">{r.title}{r.sub ? <span className="palette-sub">{r.sub}</span> : null}</span>
            <span className="palette-kind">Open</span>
          </button>
        </li>
      );
    }
    if (r.kind === "destination") {
      const Icon = destinations.find((d) => d.href === r.href)?.icon;
      return (
        <li key={r.id} id={`palette-${r.id}`} role="option" aria-selected={selected}>
          <button type="button" className="palette-row" onMouseEnter={() => setActive(index)} onClick={() => choose(r)}>
            <span className="palette-icon" aria-hidden="true">{Icon ? <Icon size={16} /> : <CornerDownLeft size={16} />}</span>
            <span className="palette-text">{r.title}</span>
            <span className="palette-kind">Go to</span>
          </button>
        </li>
      );
    }
    return (
      <li key={r.id} id={`palette-${r.id}`} role="option" aria-selected={selected}>
        <button type="button" className="palette-row" onMouseEnter={() => setActive(index)} onClick={() => choose(r)}>
          <span className="palette-icon" aria-hidden="true"><Command size={16} /></span>
          <span className="palette-text">
            {r.command.title}
            {r.command.description || r.command.note ? <span className="palette-sub">{r.command.description || r.command.note}</span> : null}
          </span>
          <span className="palette-kind">{DEPARTMENT_LABELS[r.command.department] || "Command"}</span>
        </button>
      </li>
    );
  }

  return (
    <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="palette-panel">
        <div className="palette-input">
          <SearchIcon size={18} aria-hidden="true" />
          <input
            ref={inputRef}
            role="combobox"
            aria-expanded="true"
            aria-controls="palette-list"
            placeholder="Find a record, a page or a command"
            value={query}
            aria-activedescendant={rows[active] ? `palette-${rows[active].id}` : undefined}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
              setAnswer(null);
            }}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setActive((current) => Math.min(current + 1, Math.max(rows.length - 1, 0)));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActive((current) => Math.max(current - 1, 0));
              } else if (event.key === "Enter" && rows[active]) {
                event.preventDefault();
                choose(rows[active]);
              }
            }}
          />
          <kbd className="nav-kbd">Esc</kbd>
        </div>
        {error ? <p className="palette-note ui-error">{error}</p> : null}
        {answer ? (
          <div className="palette-assist">
            <AssistantAnswer parts={answer.parts} sources={answer.sources} suggestions={answer.suggestions} checked={answer.checked} onOpen={go}
              offer={answer.offer} onMore={conversation ? () => go(`/command-centre/ask?id=${conversation}&more=1`) : undefined} />
            {conversation ? (
              <button type="button" className="ui-btn quiet small" onClick={() => go(`/command-centre/ask?id=${conversation}`)}>Open in Ask FamilyAI</button>
            ) : null}
          </div>
        ) : null}
        {assist ? (
          <div className="palette-assist">
            <p>{assist.answer}</p>
            {assist.recommended_commands[0] && DEPARTMENT_ROUTES[assist.recommended_commands[0].department] ? (
              <button className="ui-btn secondary small" type="button" onClick={() => go(DEPARTMENT_ROUTES[assist.recommended_commands[0].department])}>
                Open {DEPARTMENT_LABELS[assist.recommended_commands[0].department] || "the department"}
              </button>
            ) : null}
          </div>
        ) : null}
        <ul className="palette-list" id="palette-list" role="listbox" aria-label="Results">
          {recordGroups.filter(([g]) => g !== "Records").map(([g, items]) => items.length ? [
            <li key={g} className="palette-group" role="presentation">{g}</li>, ...items.map(row)] : null)}
          {places.length ? <li className="palette-group" role="presentation">Pages</li> : null}
          {places.map(row)}
          {recordGroups.filter(([g]) => g === "Records").map(([g, items]) => items.length ? [
            <li key={g} className="palette-group" role="presentation">Records</li>, ...items.map(row)] : null)}
          {commandRows.length ? <li className="palette-group" role="presentation">Commands you can use</li> : null}
          {commandRows.map(row)}
          {!error && rows.length === 0 ? <li className="palette-note muted" role="presentation">Nothing matches.</li> : null}
        </ul>
        <div className="palette-foot">
          <span className="muted"><kbd className="nav-kbd">↑</kbd> <kbd className="nav-kbd">↓</kbd> to move · <kbd className="nav-kbd">Enter</kbd> to open</span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <button className="ui-btn quiet small" type="button" onClick={() => void askAssist()}
              disabled={!query.trim() || !assistant?.available || asking} title={assistant && !assistant.available ? assistant.detail || assistant.label : undefined}>
              <Sparkles size={14} aria-hidden="true" />
              {asking ? "Asking" : "Ask the assistant"}
            </button>
            <AssistantTag status={assistant} />
          </span>
        </div>
      </div>
    </div>
  );
}
