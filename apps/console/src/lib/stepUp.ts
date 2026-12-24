/**
 * Risky console actions (R1) need the password and authenticator code again when the last check is more
 * than 5 minutes old. The server answers "step_up_required"; apiFetch asks the dialog registered here,
 * which sends the check, and then retries the action once.
 */
type Asker = (message: string) => Promise<boolean>;

let asker: Asker | null = null;
let pending: Promise<boolean> | null = null;

export function registerStepUp(fn: Asker | null) {
  asker = fn;
}

/** True when the person passed the check; false when they cancelled or no dialog is mounted. */
export function askStepUp(message: string): Promise<boolean> {
  if (!asker) return Promise.resolve(false);
  // Several requests failing together share one dialog.
  if (!pending) {
    pending = asker(message).finally(() => {
      pending = null;
    });
  }
  return pending;
}
