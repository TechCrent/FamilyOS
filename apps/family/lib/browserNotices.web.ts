/** Notices from this browser, switched on under Me or from Home. Only the web version has this file. */
type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

export const onIPhone = () => /iPhone|iPad/.test(navigator.userAgent);
export const canNotify = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function keyBytes(key: string) {
  return Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
}

/** Call this straight from the press: Safari refuses the question otherwise. False: the browser doesn't allow notices. */
export async function turnBrowserNoticesOn(call: Call, key: string): Promise<boolean> {
  if ((await Notification.requestPermission()) !== "granted") return false;
  const worker = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const old = await worker.pushManager.getSubscription();
  await old?.unsubscribe();
  const made = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  await call("/family-web/push/", { method: "POST", body: JSON.stringify({ endpoint: made.endpoint }) });
  return true;
}

export async function turnBrowserNoticesOff(call: Call): Promise<void> {
  await call("/family-web/push/", { method: "DELETE" });
  await (await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription())?.unsubscribe();
}
