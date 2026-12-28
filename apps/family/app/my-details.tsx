import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { DateField } from "@/design/DateField";
import { Body, ErrorNote, LinkButton, PrimaryButton, Screen, SecondaryButton, SectionHead, Segmented, Skeleton, TextField, useToast } from "@/design/ui";
import { errorText, loadError } from "@/lib/api";
import { GENDERS } from "@/lib/choices";
import { PEOPLE_FIRST_YEAR } from "@/lib/dates";
import { formatDate, toDateParam } from "@/lib/format";
import { useSession } from "@/lib/session";

const FIELDS = ["username", "legal_name", "preferred_name", "date_of_birth", "gender", "place_of_birth", "nationality", "occupation", "residence_town", "biography", "email"] as const;
type Details = Record<(typeof FIELDS)[number], string> & {
  username_change_from: string | null; former_usernames: string[]; waiting: Record<string, string>; sent_to_check?: string[]; email_note?: string;
};

/** Your own details. Opens by itself on the first sign-in, filled in with what the console entered; later it's in Me. */
export default function MyDetailsScreen() {
  const { call, renamed, status, firstTime, givenPassword, detailsSeen } = useSession();
  const toast = useToast();
  const [saved, setSaved] = useState<Details | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState(givenPassword);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [first] = useState(firstTime);

  const load = useCallback(async () => {
    try {
      const d = await call<Details>("/auth/my-details/");
      // The form first: each of these redraws the screen on its own, and it reads the form as soon as `saved` is set (PH-001).
      setForm(Object.fromEntries(FIELDS.map((f) => [f, String(d[f] ?? "")])));
      setSaved(d);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load your details"));
    }
  }, [call]);
  useEffect(() => {
    void load();
  }, [load]);

  const set = (field: string) => (value: string) => setForm((cur) => ({ ...cur, [field]: value }));
  const later = saved?.username_change_from || null;
  // The one they signed in with is filled in; typing over it chooses another.
  const passwordChanged = Boolean(newPassword) && newPassword !== givenPassword;
  const needsPassword = !givenPassword && (passwordChanged || (saved !== null && form.username.trim() !== saved.username));

  const leave = () => {
    detailsSeen();
    if (!first) router.back();
  };
  // Home opens only once the details count as seen. Going there sooner sends them straight back here.
  useEffect(() => {
    if (first && !firstTime && status === "signed-in") router.replace("/home");
  }, [first, firstTime, status]);

  async function save() {
    if (!saved) return;
    setBusy(true);
    setError(null);
    try {
      const out = await call<Details>("/auth/my-details/", {
        method: "POST",
        body: JSON.stringify({ ...form, password: givenPassword || password, new_password: passwordChanged ? newPassword : "" }),
      });
      await renamed(out);
      const said = [out.sent_to_check?.length ? "Your name or date of birth changes once a family verifier checks it." : null, out.email_note || null].filter(Boolean).join(" ");
      toast(said || "Saved");
      leave();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (!saved) {
    return (
      <Screen back={!first} title={first ? "Welcome" : "Your details"} bell={false}>
        {error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={5} />}
        {error && first ? <View style={{ marginTop: 16 }}><SecondaryButton label="Carry on without checking" onPress={leave} /></View> : null}
      </Screen>
    );
  }

  return (
    <Screen back={!first} title={first ? "Welcome" : "Your details"} bell={false}>
      <Body tone="secondary" style={{ marginBottom: 4 }}>{first ? "Check your details and change anything you like. You can also do this later in your settings." : "Change anything you like."}</Body>

      <SectionHead title="Signing in" />
      <TextField label="Username" value={form.username} onChangeText={set("username")} autoCapitalize="none" autoCorrect={false} editable={!later}
        hint={later ? `You can change it again on ${formatDate(later)}.` : "3 to 30 letters, numbers, dots, dashes or underscores."} />
      <TextField label={givenPassword ? "Password" : "New password (optional)"} value={newPassword} onChangeText={setNewPassword} secureTextEntry={!show}
        autoCapitalize="none" autoCorrect={false} autoComplete="new-password"
        hint={givenPassword ? "The one you were given. Type a new one to change it: at least 12 characters." : "At least 12 characters."} />
      <View style={{ alignItems: "flex-start", marginTop: -10, marginBottom: 6 }}><LinkButton label={show ? "Hide password" : "Show password"} onPress={() => setShow((v) => !v)} /></View>
      {needsPassword ? <TextField label="Current password" value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="password" /> : null}

      <SectionHead title="About you" />
      <TextField label="Full name" value={form.legal_name} onChangeText={set("legal_name")} autoCapitalize="words" editable={!saved.waiting.legal_name}
        hint={saved.waiting.legal_name ? `Waiting to be checked: ${saved.waiting.legal_name}` : "A family verifier checks a change."} />
      <TextField label="Known as" value={form.preferred_name} onChangeText={set("preferred_name")} autoCapitalize="words" />
      {saved.waiting.date_of_birth ? (
        <TextField label="Date of birth" value={formatDate(saved.date_of_birth)} editable={false} hint={`Waiting to be checked: ${formatDate(saved.waiting.date_of_birth)}`} />
      ) : (
        <DateField label="Date of birth" value={form.date_of_birth} onChange={set("date_of_birth")} max={toDateParam(new Date())} firstYear={PEOPLE_FIRST_YEAR} hint="A family verifier checks a change." />
      )}
      <Segmented label="Gender" value={form.gender} onChange={set("gender")} options={[...GENDERS.map((g) => ({ id: g.value, label: g.label })), { id: "", label: "Not said" }]} />
      <View style={{ height: 14 }} />
      <TextField label="Born in" value={form.place_of_birth} onChangeText={set("place_of_birth")} autoCapitalize="words" />
      <TextField label="Nationality" value={form.nationality} onChangeText={set("nationality")} autoCapitalize="words" />
      <TextField label="Work" value={form.occupation} onChangeText={set("occupation")} />
      <TextField label="Lives in" value={form.residence_town} onChangeText={set("residence_town")} autoCapitalize="words" />
      <TextField label="About me" value={form.biography} onChangeText={set("biography")} multiline style={{ minHeight: 80, textAlignVertical: "top" }} />
      <TextField label="Email" value={form.email} onChangeText={set("email")} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="email" hint="For password resets." />

      {error ? <View style={{ marginTop: 8 }}><ErrorNote message={error} /></View> : null}
      <View style={{ marginTop: 20 }}>
        <PrimaryButton label={first ? "Save and start" : "Save"} onPress={() => void save()} busy={busy} disabled={!form.username.trim() || (needsPassword && !password)} />
      </View>
    </Screen>
  );
}
