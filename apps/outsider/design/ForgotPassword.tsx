import { useEffect, useState } from "react";
import { View } from "react-native";
import { apiFetch, errorText } from "@/lib/api";
import { Body, LinkButton, PrimaryButton, Sheet, TextField } from "@/design/ui";

/** The token from a reset link ("...#token=abc") or from the token pasted on its own. */
function tokenFrom(text: string): string {
  const t = text.trim();
  const m = t.match(/[#?&]token=([^&\s]+)/);
  return decodeURIComponent(m ? m[1] : t);
}

/**
 * Forgot password (develop-readiness R4). Asks for a reset link by email, then takes the link pasted
 * from that email with a new password. Two-step sign-in is never skipped: an account with an
 * authenticator gives its code too.
 */
export function ForgotPassword({ open, onClose, onDone, initialUsername }: { open: boolean; onClose: () => void; onDone?: (message: string) => void; initialUsername?: string }) {
  const [stage, setStage] = useState<"ask" | "finish">("ask");
  const [username, setUsername] = useState(initialUsername || "");
  const [link, setLink] = useState("");
  const [needsCode, setNeedsCode] = useState<boolean | null>(null);
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The username typed on the sign-in screen comes along each time the sheet opens.
  useEffect(() => {
    if (open && initialUsername) setUsername(initialUsername);
  }, [open, initialUsername]);

  function close() {
    setStage("ask");
    setLink("");
    setNeedsCode(null);
    setPassword("");
    setAgain("");
    setCode("");
    setNote(null);
    setError(null);
    onClose();
  }

  async function ask() {
    if (!username.trim()) return setError("Enter your username.");
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<{ detail: string }>("/auth/password/reset/", { method: "POST", body: JSON.stringify({ username: username.trim() }) });
      setNote(out.detail);
      setStage("finish");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    const token = tokenFrom(link);
    if (!token) return setError("Paste the link from the email.");
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<{ needs_code: boolean }>("/auth/password/reset/complete/", { method: "POST", body: JSON.stringify({ check: true, token }) });
      setNeedsCode(out.needs_code);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    if (!password) return setError("Choose a new password.");
    if (password !== again) return setError("The new passwords don't match.");
    if (needsCode && !code.trim()) return setError("Enter the code from your authenticator, or a recovery code.");
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<{ detail: string }>("/auth/password/reset/complete/", {
        method: "POST", body: JSON.stringify({ token: tokenFrom(link), new_password: password, code: code.trim() }),
      });
      onDone?.(out.detail);
      setNote(null);
      setStage("ask");
      setNeedsCode(null);
      setLink("");
      setPassword("");
      setAgain("");
      setCode("");
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title="Forgot your password?" onClose={close}>
      {stage === "ask" ? (
        <>
          <Body tone="secondary" style={{ marginBottom: 14 }}>We'll email a link to the address on your account.</Body>
          <TextField label="Username" value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} autoComplete="username" error={error} />
          <PrimaryButton label="Email me a link" onPress={() => void ask()} busy={busy} />
          <View style={{ marginTop: 12, alignItems: "flex-start" }}>
            <LinkButton label="I already have a link" onPress={() => { setError(null); setStage("finish"); }} />
          </View>
        </>
      ) : needsCode === null ? (
        <>
          {note ? <Body tone="secondary" style={{ marginBottom: 14 }}>{note}</Body> : null}
          <TextField label="The link from the email" value={link} onChangeText={setLink} autoCapitalize="none" autoCorrect={false} hint="Copy it from the email and paste it here." error={error} />
          <PrimaryButton label="Continue" onPress={() => void check()} busy={busy} />
          <View style={{ marginTop: 12, alignItems: "flex-start" }}>
            <LinkButton label="Send another link" onPress={() => { setError(null); setStage("ask"); }} />
          </View>
        </>
      ) : (
        <>
          <TextField label="New password" value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="new-password" hint="At least 12 characters." />
          <TextField label="New password again" value={again} onChangeText={setAgain} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="new-password" error={needsCode ? null : error} />
          {needsCode ? (
            <TextField label="Authenticator or recovery code" value={code} onChangeText={setCode} autoCapitalize="none" keyboardType="number-pad" autoComplete="one-time-code" error={error} />
          ) : null}
          <PrimaryButton label="Change password" onPress={() => void finish()} busy={busy} />
        </>
      )}
    </Sheet>
  );
}
