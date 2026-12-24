"use client";

import { useEffect } from "react";
import { apiFetch } from "@/lib/api";
import { recordPage } from "@/lib/recordPages";
import { getFamilyGroupId } from "@/lib/session";

/** Pins and recently opened (Batch 10), shared with the family app; the server checks access on every read. */
export type NavRow = { pin_id?: string; kind?: "area" | "record" | "command"; type?: string; id: string; title: string; kind_label?: string };

const AREA_PAGES: Record<string, string> = {
  home: "/command-centre", tasks: "/command-centre/tasks", messages: "/command-centre/messages", finance: "/command-centre/finance",
  calendar: "/command-centre/calendar", documents: "/command-centre/documents", properties: "/command-centre/property",
  businesses: "/command-centre/business", households: "/command-centre/households", family: "/command-centre/members",
  contacts: "/command-centre/contacts", education: "/command-centre/education", welfare: "/command-centre/welfare",
  vault: "/command-centre/vault", approvals: "/command-centre/approvals", notifications: "/command-centre/notifications",
  investments: "/command-centre/finance?view=investments",
};

export function pageFor(row: { kind?: string; type?: string; id: string }): string | null {
  if (row.kind === "area") return AREA_PAGES[row.id] || null;
  return row.type ? recordPage(row.type, row.id) : null;
}

export function fetchNav<T>(path: string): Promise<T> {
  return apiFetch<T>(`/navigation/${path}`, { familyGroupId: getFamilyGroupId() });
}

/** On a page showing one record: note it in recently opened. Refused quietly for anything you can't see. */
export function useRecordOpened(type: string, id: string | null | undefined) {
  useEffect(() => {
    if (!id) return;
    apiFetch("/navigation/recent/", { method: "POST", familyGroupId: getFamilyGroupId(), body: JSON.stringify({ type, id }) }).catch(() => undefined);
  }, [type, id]);
}
