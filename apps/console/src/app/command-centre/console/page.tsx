"use client";

import { PersonPicker, useMembers } from "@/components/ui/PersonPicker";
import { askConfirm } from "@/components/ui/ask";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui/PageHeader";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDateTime } from "@/lib/format";
import { PEOPLE_DATE_MIN, today } from "@/lib/dates";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Part, Split } from "@/components/ui/Split";

type Successor = { position: number; person_id: string; name: string; available: boolean; declined: boolean };

type AuditRow = {
  id: string;
  action: string;
  summary: string;
  actor: string | null;
  created_at: string;
};

type CreatedAccount = {
  username: string;
  realm: string;
  handoff_code: string;
  emailed?: boolean;
};

export default function ConsolePage() {
  const [audit, setAudit] = useState<AuditRow[]>([]);
  // The 1st, 2nd and 3rd successors, chosen from the family's members.
  const [successors, setSuccessors] = useState<string[]>(["", "", ""]);
  const [line, setLine] = useState<Successor[]>([]);
  const { members, reload } = useMembers();
  // Someone already on the tree, picked here or sent from their profile. Empty: a new person.
  const asked = useSearchParams().get("person") || "";
  const [person, setPerson] = useState(asked);
  const [known, setKnown] = useState<{ id: string; has_birth_date: boolean } | null>(null);
  const [username, setUsername] = useState("");
  const [legalName, setLegalName] = useState("");
  const [dateOfBirth, setDateOfBirth] = useState("");
  const [email, setEmail] = useState("");
  const [realm, setRealm] = useState("family");
  const [created, setCreated] = useState<CreatedAccount | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const call = useCallback(<T,>(path: string, init: RequestInit = {}) => {
    return apiFetch<T>(path, { token: getToken(), familyGroupId: getFamilyGroupId(), ...init });
  }, []);

  const load = useCallback(() => {
    Promise.all([
      call<{ successors: Successor[] }>("/auth/console/succession/"),
      call<AuditRow[]>("/auth/console/audit/"),
    ])
      .then(([line, trace]) => {
        setLine(line.successors);
        setSuccessors([0, 1, 2].map((i) => line.successors[i]?.person_id || ""));
        setAudit(trace);
      })
      .catch((err: Error) => setError(err.message));
  }, [call]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  useEffect(() => {
    if (!person) return;
    let current = true;
    call<{ id: string; has_birth_date: boolean }>(`/families/people/${person}/`)
      .then((found) => { if (current) setKnown(found); })
      .catch((err: Error) => { if (current) setError(err.message); });
    return () => { current = false; };
  }, [call, person]);
  const needsBirthDate = !person || (known?.id === person && !known.has_birth_date);

  /** Without `done`, the action returns what to say. */
  async function run(action: () => Promise<unknown>, done?: string) {
    setError(null);
    setMessage(null);
    try {
      const said = await action();
      setMessage(done ?? String(said));
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  const createAccount = () =>
    run(async () => {
      const inFamily = Boolean(person) || realm === "family";
      const send = (confirmed: boolean) => call<CreatedAccount>("/auth/console/accounts/", {
        method: "POST",
        body: JSON.stringify({
          username,
          ...(person ? { person_id: person } : { legal_name: legalName, confirm_duplicate: confirmed }),
          date_of_birth: needsBirthDate ? dateOfBirth : undefined,
          realm: inFamily ? "family" : realm,
          family_group_id: inFamily ? getFamilyGroupId() : null,
          email: email.trim() || undefined,
        }),
      });
      setCreated(null);
      let result: CreatedAccount;
      try {
        result = await send(false);
      } catch (err) {
        if ((err as { code?: string }).code !== "possible_duplicate") throw err;
        if (!(await askConfirm((err as Error).message, { title: "Already on the tree?", confirmLabel: "It's someone else" }))) {
          throw new Error("No account was created.");
        }
        result = await send(true);
      }
      setCreated(result);
      setPerson("");
      reload();
      setUsername("");
      setLegalName("");
      setDateOfBirth("");
      setEmail("");
      return result.emailed
        ? "Account created. We emailed them their username and one-time code."
        : result.emailed === false
          ? "Account created, but the email couldn't be sent. Give them the handoff code below yourself."
          : "Account created. Give the handoff code to that person. It is not the password.";
    });


  const saveLine = () =>
    run(
      () =>
        call("/auth/console/succession/", {
          method: "POST",
          body: JSON.stringify({ successors: successors.filter(Boolean) }),
        }),
      "Successor line saved.",
    );

  return (
    <div>
      <PageHeader title="Console" intro="Create accounts, approve devices, and name who receives this office." />
      {message ? <p className="notice notice-done" role="status">{message}</p> : null}
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}

      <Split label="Console" kind="pill" param="tab">
        <Part label="New account">
          <section className="section-card property-module">
            <h2>New account</h2>
            <PersonPicker
              label="Already on the family tree"
              valueKey="person_id"
              value={person}
              exclude={members.filter((m) => m.has_account || m.status !== "active").map((m) => m.person_id)}
              onChange={setPerson}
              help="Leave empty for someone new."
            />
            <label className="field">
              Username
              <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
            </label>
            {person ? null : (
              <label className="field">
                Legal name
                <input value={legalName} onChange={(e) => setLegalName(e.target.value)} />
              </label>
            )}
            {needsBirthDate ? (
              <label className="field">
                Date of birth
                <input type="date" min={PEOPLE_DATE_MIN} max={today()} value={dateOfBirth} onChange={(e) => setDateOfBirth(e.target.value)} />
              </label>
            ) : null}
            <label className="field">
              Email (optional)
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
              <span className="muted">We email them their username and one-time code. They can also use this email for password resets once they confirm it.</span>
            </label>
            {person ? null : (
              <label className="field">
                Sign-in
                <SearchSelect value={realm} onChange={(e) => setRealm(e.target.value)}>
                  <option value="family">Family (FamilyOS)</option>
                  <option value="outside">Wider family (Family Circle)</option>
                </SearchSelect>
              </label>
            )}
            <button className="btn" onClick={createAccount}>
              Create account
            </button>
            {created ? (
              <p>
                Handoff code for {created.username}: <code>{created.handoff_code}</code>
              </p>
            ) : null}
          </section>
        </Part>

        <Part label="Devices">
          <section className="section-card property-module">
            <h2>Devices</h2>
            <p className="muted">
              Approving and revoking everyone&apos;s devices is on the <Link href="/command-centre/security">Security</Link> page, with their sessions and
              sign-in protection.
            </p>
          </section>
        </Part>

        <Part label="Office trace">
          <section className="section-card property-module">
            <h2>Office trace</h2>
            <p className="muted">What the office did. These rows stay.</p>
            {audit.length === 0 ? <p className="muted">Nothing recorded yet.</p> : null}
            <ul className="list">
              {audit.map((row) => (
                <li key={row.id}>
                  <strong>{row.summary}</strong>
                  <div className="muted">
                    {row.actor || "system"} · {formatDateTime(row.created_at)}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </Part>

        <Part label="Successors">
          <section className="section-card property-module">
            <h2>Successor line</h2>
            <p className="muted">
              Choose up to three family members with the family app. They are told nothing while you are active. When you retire,
              or two people (or a family vote) confirm you have died or are incapacitated, the first available successor is told.
              If they decline, aren&apos;t available or have died, the next in line steps in.
            </p>
            {[0, 1, 2].map((i) => (
              <PersonPicker
                key={i}
                label={["1st successor", "2nd successor", "3rd successor"][i]}
                valueKey="person_id"
                value={successors[i]}
                exclude={[...successors.filter((id, j) => id && j !== i), ...members.filter((m) => !m.has_account).map((m) => m.person_id)]}
                onChange={(id) => setSuccessors((cur) => cur.map((v, j) => (j === i ? id : v)))}
              />
            ))}
            {line.some((x) => !x.available) ? (
              <p className="muted small">
                {line.filter((x) => !x.available).map((x) => `${x.name} ${x.declined ? "declined" : "isn't available"}`).join("; ")}. The next in line steps in.
              </p>
            ) : null}
            <button className="btn" onClick={saveLine}>
              Save line
            </button>
          </section>
        </Part>
      </Split>
    </div>
  );
}
