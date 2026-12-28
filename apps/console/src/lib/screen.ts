/** Which console screen someone is on, for FamilyAI: apart from the rest, so it can be tested. */
import { recordTypeOf } from "./recordPages.ts";

const ROOT = "/command-centre";
/** Pages whose address differs from the assistant's name for the area. The server ignores names it doesn't know. */
const AREA_OF: Record<string, string> = { property: "properties", members: "family", business: "businesses" };

export type AskContext = { screen: string; area: string; type?: string; id?: string };

/** "/command-centre/finance" is "finance"; the console's first page is "home". */
export function screenOf(pathname: string): string {
  const rest = pathname.startsWith(ROOT) ? pathname.slice(ROOT.length) : pathname;
  return rest.replace(/^\/+|\/+$/g, "").toLowerCase() || "home";
}

/** The screen, its area, and the record open on it, so "this fund" means the one on screen. The server checks it again. */
export function askContext(pathname: string, search: string): AskContext {
  const screen = screenOf(pathname);
  const type = recordTypeOf(pathname);
  const id = new URLSearchParams(search).get("id");
  return { screen, area: AREA_OF[screen] || screen, ...(type && id ? { type, id } : {}) };
}
