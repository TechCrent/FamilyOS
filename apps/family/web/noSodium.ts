/** The vault isn't on the web (ADR 0007), so its encryption library isn't sent to browsers. */
export const ready: Promise<void> = Promise.reject(new Error("Not available on the web."));
ready.catch(() => undefined);
