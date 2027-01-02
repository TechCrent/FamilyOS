import { useCallback, useEffect, useMemo } from "react";
import { type Href, router } from "expo-router";
import { Pin, PinOff } from "lucide-react-native";
import { routeFor as pathFor } from "./recordRoutes";
import { useSession } from "./session";
import { useApi } from "./useApi";

/** Pins and recently opened (Batch 10). The server keeps only references and checks access on every read. */
export type PinRow = { pin_id: string; kind: "area" | "record" | "command"; type?: string; id: string; title: string; kind_label?: string };
export type RecentRow = { type: string; id: string; title: string; kind_label: string; opened_at: string };

export type RecordType =
  | "ApprovalRequest" | "FinancialEntity" | "Business" | "Deal" | "WelfareCase" | "ContactRecord" | "Document"
  | "Event" | "Household" | "Investment" | "Person" | "Property" | "Task" | "Conversation";

export const routeFor = (row: { kind?: string; type?: string; id: string }) => pathFor(row) as Href | null;

export function openRow(row: { kind?: string; type?: string; id: string }) {
  const href = routeFor(row);
  if (href) router.push(href);
}

/** Your pins, shared by every screen that shows or changes them. */
export function usePins() {
  return useApi<PinRow[]>("/navigation/pins/");
}

export function useRecent() {
  return useApi<RecentRow[]>("/navigation/recent/");
}

/**
 * On a record's screen: notes it in your recently opened list, and gives the top-bar action to pin it to
 * Home or unpin it. The server refuses both for anything you can't see, so nothing here needs checking.
 */
export function useRecordNav(type: RecordType, id: string | undefined) {
  const { call } = useSession();
  const pins = usePins();
  useEffect(() => {
    if (!id) return;
    call("/navigation/recent/", { method: "POST", body: JSON.stringify({ type, id }) }).catch(() => undefined);
  }, [call, type, id]);
  const pinned = pins.data?.find((p) => p.kind === "record" && p.type === type && p.id === id);
  const toggle = useCallback(async () => {
    try {
      if (pinned) await call(`/navigation/pins/${pinned.pin_id}/`, { method: "DELETE" });
      else await call("/navigation/pins/", { method: "POST", body: JSON.stringify({ kind: "record", type, id }) });
    } catch {
      // A full set of pins or lost access: the next load shows how things really are.
    }
    await pins.reload();
  }, [call, id, pinned, pins, type]);
  return useMemo(
    () => (id && pins.data ? { icon: pinned ? PinOff : Pin, label: pinned ? "Unpin from Home" : "Pin to Home", onPress: () => void toggle() } : undefined),
    [id, pinned, pins.data, toggle],
  );
}
