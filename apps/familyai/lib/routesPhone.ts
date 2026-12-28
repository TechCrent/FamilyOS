import * as SecureStore from "expo-secure-store";
import type { Route } from "./routes";

/** The remembered routes, kept on this phone only. One entry per route, and a list of their names. They
 * hold control names, never typed words (routes.ts); all go when the person signs out. */
const INDEX = "familyai.routes.v1";
const MOST = 24;
const entry = (key: string) => `familyai.route.${key.replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 120)}`;

async function index(): Promise<string[]> {
  try {
    const list = JSON.parse((await SecureStore.getItemAsync(INDEX)) || "[]");
    return Array.isArray(list) ? list.filter((k) => typeof k === "string") : [];
  } catch {
    return [];
  }
}

export async function findRoute(key: string): Promise<Route | null> {
  try {
    const raw = await SecureStore.getItemAsync(entry(key));
    const route = raw ? (JSON.parse(raw) as Route) : null;
    return route && route.key === key && Array.isArray(route.steps) ? route : null;
  } catch {
    return null;
  }
}

export async function saveRoute(route: Route): Promise<void> {
  await SecureStore.setItemAsync(entry(route.key), JSON.stringify(route));
  const kept = [route.key, ...(await index()).filter((k) => k !== route.key)];
  for (const old of kept.slice(MOST)) await SecureStore.deleteItemAsync(entry(old)).catch(() => undefined);
  await SecureStore.setItemAsync(INDEX, JSON.stringify(kept.slice(0, MOST)));
}

export async function forgetRoute(key: string): Promise<void> {
  await SecureStore.deleteItemAsync(entry(key)).catch(() => undefined);
  await SecureStore.setItemAsync(INDEX, JSON.stringify((await index()).filter((k) => k !== key))).catch(() => undefined);
}

export async function clearRoutes(): Promise<void> {
  for (const key of await index()) await SecureStore.deleteItemAsync(entry(key)).catch(() => undefined);
  await SecureStore.deleteItemAsync(INDEX).catch(() => undefined);
}
