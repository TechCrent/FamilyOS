import { useState } from "react";
import { errorText } from "@/lib/api";
import type { AssistantStatus } from "@/lib/assistant";
import { useAssistantStatus } from "@/lib/assistant";
import { useSession } from "@/lib/session";
import { Meta, ToggleRow, useToast } from "./ui";

/**
 * The assistant's switches, on FamilyAI's page. Off by default. While the assistant is "Coming soon", or off for the
 * family, the switch shows but can't be used.
 */
export function AssistantToggle({ onChanged }: { onChanged?: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const status = useAssistantStatus();
  const [busy, setBusy] = useState(false);
  const s = status.data;
  if (!s) return null;

  if (s.status === "coming_soon" || s.status === "off_for_family") {
    return (
      <>
        <ToggleRow label="Assistant" value={false} onChange={() => undefined} disabled />
        <Meta style={{ marginTop: 6 }}>{s.status === "coming_soon" ? "Coming soon." : "Off for the family for now."}</Meta>
      </>
    );
  }

  async function change(next: boolean, field: "enabled" | "actions_enabled" = "enabled") {
    setBusy(true);
    try {
      await call<AssistantStatus>("/assistant/me/", { method: "PUT", body: JSON.stringify({ [field]: next }) });
      await status.reload();
      onChanged?.();
    } catch (err) {
      toast(errorText(err, "Couldn't change the assistant. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <ToggleRow label="Assistant" value={s.personal_enabled} onChange={(v) => void change(v)} disabled={busy} />
      <Meta style={{ marginTop: 6 }}>
        {s.personal_enabled
          ? s.status === "paused_cap" ? s.detail : "Turning it off deletes your past questions."
          : "Ask about records you can see."}
      </Meta>
      {s.personal_enabled ? (
        <>
          <ToggleRow label="Let FamilyAI do things" value={Boolean(s.actions_enabled)} style={{ marginTop: 12 }}
            onChange={(v) => void change(v, "actions_enabled")} disabled={busy} />
          <Meta style={{ marginTop: 6 }}>
            {s.actions_enabled
              ? "Nothing happens until you tap Confirm."
              : "Off until you turn it on."}
          </Meta>
        </>
      ) : null}
    </>
  );
}
