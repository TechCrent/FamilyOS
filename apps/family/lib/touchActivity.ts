// The family app auto-locks after 15 minutes without use. Only a person touching the screen is
// use: requests made with no touch for a while (screens refreshing by themselves, loading on return) are sent as
// quiet refreshes, which the server doesn't count as activity.
export const QUIET_AFTER_MS = 2 * 60 * 1000;

let lastTouch = 0;

export function noteTouch(now = Date.now()): void {
  lastTouch = now;
}

export function isQuiet(now = Date.now()): boolean {
  return now - lastTouch > QUIET_AFTER_MS;
}
