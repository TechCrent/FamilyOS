/** The web version keeps no records in the browser, so there is nothing to show offline (ADR 0007). */
export function saveOffline(_person: string, _path: string, _value: unknown): void {}

export async function loadOffline(_person: string, _path: string): Promise<{ at: string; value: unknown } | null> {
  return null;
}

export async function forgetOffline(): Promise<void> {}
