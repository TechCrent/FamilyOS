import { useEffect, useState } from "react";
import { History, LayoutGrid, Pin } from "lucide-react-native";
import { useSession } from "@/lib/session";
import { openRow, usePins, useRecent, type PinRow } from "@/lib/navigation";
import { useRefocus } from "@/lib/useRefocus";
import { Meta, Row, Rows, SectionHead, Sheet, ToggleRow, useToast } from "./ui";

/** Areas you can pin, in the order they're offered. The server keeps the same list. */
const AREAS: [string, string][] = [
  ["tasks", "Tasks"], ["messages", "Messages"], ["finance", "Finance"], ["calendar", "Calendar"], ["documents", "Documents"],
  ["properties", "Property"], ["businesses", "Businesses"], ["households", "Households"], ["family", "Family"],
  ["contacts", "Contacts"], ["education", "Education"], ["welfare", "Welfare"], ["vault", "Vault"], ["approvals", "Approvals"],
];

/** Home's pinned areas and records (Batch 10.2). Records are pinned from their own page. */
export function PinnedOnHome({ refreshKey = 0 }: { refreshKey?: number }) {
  const { call } = useSession();
  const toast = useToast();
  const pins = usePins();
  const [editing, setEditing] = useState(false);
  useRefocus(() => void pins.reload());
  const { reload: reloadPins } = pins;
  useEffect(() => {
    if (refreshKey) void reloadPins();
  }, [refreshKey, reloadPins]);
  const rows = pins.data || [];

  async function setArea(id: string, on: boolean) {
    try {
      const pin = rows.find((p) => p.kind === "area" && p.id === id);
      if (on && !pin) await call("/navigation/pins/", { method: "POST", body: JSON.stringify({ kind: "area", id }) });
      if (!on && pin) await call(`/navigation/pins/${pin.pin_id}/`, { method: "DELETE" });
    } catch (err) {
      toast(err instanceof Error ? err.message : "Couldn't change that.");
    }
    await pins.reload();
  }

  async function unpin(p: PinRow) {
    try {
      await call(`/navigation/pins/${p.pin_id}/`, { method: "DELETE" });
    } catch (err) {
      // Said, as area pins do.
      toast(err instanceof Error ? err.message : "Couldn't unpin that.");
    }
    await pins.reload();
  }

  if (!pins.data) return null;
  return (
    <>
      <SectionHead title="Pinned" aside={rows.length || undefined} action={{ label: "Edit", onPress: () => setEditing(true) }} />
      {rows.length ? (
        <Rows>
          {rows.map((p) => (
            <Row key={p.pin_id} icon={p.kind === "area" ? LayoutGrid : Pin} title={p.title} meta={p.kind === "record" ? p.kind_label : undefined}
              strong={false} onPress={() => openRow(p)} />
          ))}
        </Rows>
      ) : (
        <Meta>Pin areas here with Edit, or a record from its own page.</Meta>
      )}
      <Sheet open={editing} title="Pinned on Home" onClose={() => setEditing(false)}>
        {AREAS.map(([id, label]) => (
          <ToggleRow key={id} label={label} value={rows.some((p) => p.kind === "area" && p.id === id)} onChange={(v) => void setArea(id, v)} />
        ))}
        {rows.some((p) => p.kind === "record") ? (
          <>
            <SectionHead title="Records" />
            <Rows>
              {rows.filter((p) => p.kind === "record").map((p) => (
                <Row key={p.pin_id} icon={Pin} title={p.title} meta="Tap to unpin" strong={false} onPress={() => void unpin(p)} />
              ))}
            </Rows>
          </>
        ) : null}
      </Sheet>
    </>
  );
}

/** The last few things you opened (Batch 10.3). Private to you, cleared when you sign out. */
export function RecentOnHome({ limit = 5, refreshKey = 0 }: { limit?: number; refreshKey?: number }) {
  const recent = useRecent();
  useRefocus(() => void recent.reload());
  const { reload: reloadRecent } = recent;
  useEffect(() => {
    if (refreshKey) void reloadRecent();
  }, [refreshKey, reloadRecent]);
  const rows = (recent.data || []).slice(0, limit);
  if (!rows.length) return null;
  return (
    <>
      <SectionHead title="Recently opened" />
      <Rows>
        {rows.map((r) => (
          <Row key={`${r.type}:${r.id}`} icon={History} title={r.title} meta={r.kind_label} strong={false} onPress={() => openRow(r)} />
        ))}
      </Rows>
    </>
  );
}
