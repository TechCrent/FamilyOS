/** This browser's own random number, so the console's approval covers this browser only. It opens nothing by itself. */
const DEVICE_KEY = "fos.browserId";

export async function getDeviceId(): Promise<string> {
  const kept = localStorage.getItem(DEVICE_KEY);
  if (kept) return kept;
  const made = Array.from(crypto.getRandomValues(new Uint8Array(24)), (b) => b.toString(16).padStart(2, "0")).join("");
  localStorage.setItem(DEVICE_KEY, made);
  return made;
}

export async function hasSignedInOnThisInstall(): Promise<boolean> {
  return true;
}

export async function markInstallSignedIn(): Promise<void> {}

const first = (ua: string, names: [RegExp, string][]) => names.find(([test]) => test.test(ua))?.[1];

/** "Safari on iPhone", for the console's list. */
export function deviceLabel(): string {
  const ua = navigator.userAgent;
  const browser = first(ua, [[/Edg/, "Edge"], [/Firefox|FxiOS/, "Firefox"], [/OPR/, "Opera"], [/Chrome|CriOS/, "Chrome"], [/Safari/, "Safari"]]);
  const device = first(ua, [[/iPhone/, "iPhone"], [/iPad/, "iPad"], [/Android/, "Android"], [/Windows/, "Windows"], [/Mac/, "Mac"], [/Linux/, "Linux"]]);
  return `${browser || "Browser"} on ${device || "a computer"}`;
}
