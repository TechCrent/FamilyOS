/** Offered once, when linked and open, on Home, with nothing else running over it. */
export function offerNow(state: { seen: boolean; ready: boolean; path: string | undefined; running: boolean; paused: boolean }): boolean {
  return !state.seen && state.ready && !state.running && !state.paused && state.path === "/";
}
