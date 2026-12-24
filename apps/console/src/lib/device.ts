// Identifies this computer at sign-in. Chrome, Edge, and Firefox on the same
// machine present the same identifier. The browser name is not part of it.
// The password is still required; this never authenticates on its own.

function machineSignals(): string {
  // Language is a browser setting. Chrome sometimes reports "en-US" and
  // sometimes "en-US,en" on this same computer, which was registering a second
  // device and blocking sign-in.
  const platform = navigator.platform || "unknown";
  const display =
    typeof screen === "undefined" ? "" : `${screen.width}x${screen.height}x${screen.colorDepth}`;
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  return [
    platform,
    String(navigator.hardwareConcurrency || ""),
    display,
    timezone,
    String(navigator.maxTouchPoints || 0),
  ].join("|");
}

export function getDeviceId(): string {
  return `device:${machineSignals()}`;
}

export function deviceLabel(): string {
  const platform = navigator.platform || "";
  if (platform === "iPhone") return "iPhone";
  if (platform === "iPad") return "iPad";
  if (/Win/.test(platform)) return "Windows PC";
  if (/Mac/.test(platform)) return "Mac";
  if (/Android/.test(navigator.userAgent)) return "Android device";
  if (/Linux|arm|aarch64/i.test(platform) && /Mobile|Android/.test(navigator.userAgent)) return "Android device";
  if (/Linux/.test(platform)) return "Linux PC";
  return "This device";
}
