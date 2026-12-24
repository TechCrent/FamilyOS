import { useEffect, useState } from "react";
import { apiFetch, errorText } from "@/lib/api";
import { deviceLabel, getDeviceId } from "@/lib/device";
import { Body, PrimaryButton, Sheet, TextField } from "@/design/ui";

/**
 * Finishing an assisted recovery on the phone itself: the one-time code handed over in
 * person and a new password. The phone it's finished on is the one trusted afterwards.
 */
export function RecoveryCode({ open, onClose, onDone, initialUsername, title }: {
  open: boolean; onClose: () => void; onDone: (username: string, message: string) => void; initialUsername?: string; title: string;
}) {
  const [username, setUsername] = useState(initialUsername || "");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open && initialUsername) setUsername(initialUsername);
  }, [open, initialUsername]);

  function close() {
    setCode("");
    setPassword("");
    setAgain("");
    setError(null);
    onClose();
  }

  async function finish() {
    if (!username.trim() || !code.trim()) return setError("Enter your username and the code.");
    if (!password) return setError("Choose a new password.");
    if (password !== again) return setError("The new passwords don't match.");
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<{ detail?: string }>("/auth/recovery/complete/", {
        method: "POST",
        body: JSON.stringify({
          username: username.trim(), code: code.trim(), new_password: password,
          device_fingerprint: await getDeviceId(), device_label: deviceLabel(),
        }),
      });
      const name = username.trim();
      setCode("");
      setPassword("");
      setAgain("");
      onDone(name, out?.detail || "Your password is changed. Sign in with it now.");
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title={title} onClose={close}>
      <Body tone="secondary" style={{ marginBottom: 14 }}>Enter the code you were given and choose a new password.</Body>
      <TextField label="Username" value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} autoComplete="username" />
      <TextField label="Code" value={code} onChangeText={setCode} autoCapitalize="characters" autoCorrect={false} hint="For example 3F2A-9C1B-77D0-A4E5." />
      <TextField label="New password" value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="new-password" hint="At least 12 characters." />
      <TextField label="New password again" value={again} onChangeText={setAgain} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="new-password" error={error} />
      <PrimaryButton label="Change password" onPress={() => void finish()} busy={busy} />
    </Sheet>
  );
}
