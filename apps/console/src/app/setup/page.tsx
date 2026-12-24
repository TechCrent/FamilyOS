"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Check, Copy, Download } from "lucide-react";
import QRCode from "qrcode";
import { apiFetch } from "@/lib/api";
import { deviceLabel, getDeviceId } from "@/lib/device";
import { newSessionKey } from "@/lib/deviceKey";
import { clearSession, setSession } from "@/lib/session";
import { Mark } from "@/components/brand/Mark";
import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextField } from "@/components/ui/TextField";
import { CodeBoxes, GrowingTree, PasswordHints, STEPS, StepRail } from "./parts";

type Details = {
  setup_code: string; family_name: string; legal_name: string; date_of_birth: string;
  admin_username: string; admin_password: string; member_username: string; member_password: string;
};
type Field = keyof Details | "otp_code";
type Authenticator = { secret: string; qr: string; username: string };
type Finished = { session_id: string; family_group_id: string; account: { username: string }; recovery_codes: string[] };
type Problem = { message: string; field?: Field };
type Opening = "checking" | "open" | "closed" | "unreachable";

const EMPTY: Details = {
  setup_code: "", family_name: "", legal_name: "", date_of_birth: "",
  admin_username: "", admin_password: "", member_username: "", member_password: "",
};
const STEP_OF: Record<Field, number> = {
  setup_code: 0, family_name: 1, legal_name: 2, date_of_birth: 2,
  admin_username: 3, admin_password: 3, member_username: 3, member_password: 3, otp_code: 4,
};
const AUTHENTICATOR = 4;
const HEADINGS = [
  ["Welcome", "Enter the setup code you saved on the server."],
  ["Name your family", "Everyone will see this name in the apps."],
  ["Who are you?", "You'll be the first person in the family."],
  ["Your two sign-ins", "One for this console, one for the family app on your phone."],
  ["Protect the console", "Scan this with an authenticator app, then enter the code it shows."],
] as const;

function toProblem(err: unknown): Problem {
  const details = (err as { details?: { field?: Field } }).details;
  return { message: err instanceof Error ? err.message : "Something went wrong. Try again.", field: details?.field };
}

export default function SetupPage() {
  const router = useRouter();
  const [opening, setOpening] = useState<Opening>("checking");
  const [step, setStep] = useState(0);
  const [back, setBack] = useState(false);
  const [details, setDetails] = useState<Details>(EMPTY);
  const [authenticator, setAuthenticator] = useState<Authenticator | null>(null);
  const [otp, setOtp] = useState("");
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [finished, setFinished] = useState<Finished | null>(null);

  useEffect(() => {
    let live = true;
    apiFetch<{ needed: boolean; ready: boolean }>("/auth/setup/")
      .then((s) => {
        if (!live) return;
        if (!s.needed) router.replace("/login");
        else setOpening(s.ready ? "open" : "closed");
      })
      .catch(() => { if (live) setOpening("unreachable"); });
    return () => { live = false; };
  }, [router]);

  function goTo(next: number) {
    setBack(next < step);
    setStep(next);
  }

  function field(name: keyof Details) {
    return {
      name,
      value: details[name],
      required: true,
      error: problem?.field === name ? problem.message : null,
      onChange: (e: { target: { value: string } }) => {
        const value = e.target.value;
        setDetails((d) => ({ ...d, [name]: value }));
        if (problem) setProblem(null);
      },
    };
  }

  async function prepareAuthenticator() {
    const made = await apiFetch<{ secret: string; otpauth_uri: string }>("/auth/setup/authenticator/", {
      method: "POST", body: JSON.stringify(details),
    });
    // Going back and forth keeps the code already scanned, unless the account name in it changed.
    if (authenticator?.username === details.admin_username) return;
    setAuthenticator({ secret: made.secret, qr: await QRCode.toDataURL(made.otpauth_uri, { margin: 1, width: 200 }), username: details.admin_username });
  }

  async function finish(code: string) {
    clearSession();
    const proofKey = await newSessionKey();
    const done = await apiFetch<Finished>("/auth/setup/finish/", {
      method: "POST",
      body: JSON.stringify({
        ...details, secret: authenticator?.secret, otp_code: code,
        device_label: deviceLabel(), device_fingerprint: getDeviceId(), proof_key: proofKey,
      }),
    });
    setSession({ sessionId: done.session_id, familyGroupId: done.family_group_id, username: done.account.username });
    setDetails((d) => ({ ...EMPTY, family_name: d.family_name, legal_name: d.legal_name }));
    setFinished(done);
  }

  async function attempt(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (err) {
      const found = toProblem(err);
      setProblem(found);
      setOtp("");
      if (found.field && STEP_OF[found.field] !== step) goTo(STEP_OF[found.field]);
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void attempt(async () => {
      if (step === AUTHENTICATOR) return finish(otp);
      if (step === 0) await apiFetch("/auth/setup/code/", { method: "POST", body: JSON.stringify({ setup_code: details.setup_code }) });
      if (step === AUTHENTICATOR - 1) await prepareAuthenticator();
      goTo(step + 1);
    });
  }

  function onCode(code: string) {
    setOtp(code);
    if (problem) setProblem(null);
    if (code.length === 6) void attempt(() => finish(code));
  }

  if (opening !== "open") return <Waiting opening={opening} />;

  const [title, intro] = HEADINGS[step];
  return (
    <main className="setup-page">
      <aside className="setup-side">
        <p className="login-brand"><Mark size={22} />FamilyOS</p>
        <GrowingTree stage={finished ? STEPS.length : step} family={details.family_name} person={details.legal_name} />
      </aside>
      <section className="setup-main">
        {finished ? <Ready done={finished} family={details.family_name} onOpen={() => router.push("/command-centre")} /> : (
          <div className="setup-card">
            <StepRail step={step} />
            <form key={step} onSubmit={onSubmit} className="setup-step" data-back={back} data-problem={Boolean(problem)}>
              <p className="setup-count" aria-live="polite">Step {step + 1} of {STEPS.length}</p>
              <h1>{title}</h1>
              <p className="muted">{intro}</p>
              <div className="setup-fields">
                {step === 0 ? <TextField label="Setup code" type="password" reveal autoComplete="off" autoFocus {...field("setup_code")} /> : null}
                {step === 1 ? <TextField label="Family name" maxLength={255} autoComplete="off" autoFocus placeholder="Appiah Family" {...field("family_name")} /> : null}
                {step === 2 ? (
                  <>
                    <TextField label="Your full name" maxLength={255} autoComplete="name" autoFocus {...field("legal_name")} />
                    <TextField label="Date of birth" type="date" min="1900-01-01" autoComplete="bday" {...field("date_of_birth")} />
                  </>
                ) : null}
                {step === 3 ? (
                  <>
                    <fieldset>
                      <legend>This console</legend>
                      <TextField label="Username" maxLength={150} autoComplete="off" autoCapitalize="none" autoFocus {...field("admin_username")} />
                      <TextField label="Password" type="password" reveal autoComplete="new-password" {...field("admin_password")} />
                      <PasswordHints value={details.admin_password} />
                    </fieldset>
                    <fieldset>
                      <legend>The family app</legend>
                      <TextField label="Username" maxLength={150} autoComplete="off" autoCapitalize="none" {...field("member_username")} />
                      <TextField label="Password" type="password" reveal autoComplete="new-password" {...field("member_password")} />
                      <PasswordHints value={details.member_password} other={details.admin_password} />
                    </fieldset>
                  </>
                ) : null}
                {step === AUTHENTICATOR && authenticator ? (
                  <>
                    <div className="setup-scan">
                      {/* eslint-disable-next-line @next/next/no-img-element -- a QR code made in the page */}
                      <img src={authenticator.qr} alt="QR code for your authenticator app" width={176} height={176} />
                      <details><summary>Can&apos;t scan it?</summary><p>Type this key into the app:</p><code>{authenticator.secret.match(/.{1,4}/g)?.join(" ")}</code></details>
                    </div>
                    <CodeBoxes value={otp} onChange={onCode} disabled={busy} invalid={problem?.field === "otp_code"} />
                  </>
                ) : null}
              </div>
              {problem && (!problem.field || problem.field === "otp_code") ? <ErrorText>{problem.message}</ErrorText> : null}
              <div className="setup-actions">
                {step > 0 ? <Button type="button" variant="quiet" disabled={busy} onClick={() => { setProblem(null); goTo(step - 1); }}><ArrowLeft size={16} aria-hidden="true" />Back</Button> : <span />}
                <Button type="submit" className="setup-next" disabled={busy || (step === AUTHENTICATOR && otp.length < 6)}>
                  {busy ? "One moment" : step === AUTHENTICATOR ? "Finish" : "Continue"}
                  {busy ? <span className="setup-spin" aria-hidden="true" /> : <ArrowRight size={16} aria-hidden="true" />}
                </Button>
              </div>
            </form>
          </div>
        )}
      </section>
    </main>
  );
}

function Waiting({ opening }: { opening: Opening }) {
  return (
    <main className="login-page">
      {opening === "checking" ? <div className="setup-pulse" role="status"><Mark size={44} /><span className="sr-only">Loading</span></div> : (
        <div className="panel login-card">
          <p className="login-brand"><Mark size={22} />FamilyOS</p>
          <h1>{opening === "closed" ? "Almost ready" : "Can't reach the server"}</h1>
          <p className="muted">{opening === "closed"
            ? "Add a setup code to the server first: a variable named SETUP_CODE, 12 characters or more. Then reload this page."
            : "Check your connection, then try again."}</p>
          <Button className="login-submit" onClick={() => window.location.reload()}>Try again</Button>
        </div>
      )}
    </main>
  );
}

function Ready({ done, family, onOpen }: { done: Finished; family: string; onOpen: () => void }) {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const text = done.recovery_codes.join("\n");

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([`FamilyOS console recovery codes\n\n${text}\n`], { type: "text/plain" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "console-recovery-codes.txt";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="setup-card setup-ready">
      <span className="setup-tick" aria-hidden="true"><Check size={30} strokeWidth={3} /></span>
      <h1 tabIndex={-1} ref={heading}>{family} is ready</h1>
      <p className="muted">Save these recovery codes. Each one signs you in once if you lose your authenticator, and they won&apos;t be shown again.</p>
      <ul className="setup-codes">{done.recovery_codes.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
      <div className="setup-save">
        <Button variant="secondary" onClick={() => void copy()}>{copied ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}{copied ? "Copied" : "Copy"}</Button>
        <Button variant="secondary" onClick={download}><Download size={16} aria-hidden="true" />Download</Button>
      </div>
      <Checkbox label="I've saved my recovery codes" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
      <Button className="login-submit" disabled={!saved} onClick={onOpen}>Open the console</Button>
    </div>
  );
}
