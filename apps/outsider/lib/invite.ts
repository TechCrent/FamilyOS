/** Joining by invite: the QR opens this app with a code that only the server can
 * check. These are the rules that don't need the phone. */

/** The server's codes are URL-safe base64, 32 characters today. */
const INVITE_CODE = /^[A-Za-z0-9_-]{16,64}$/;

/** The invite code from a link, or null when the link doesn't carry one in the server's shape. */
export function inviteCode(value: string | string[] | undefined): string | null {
  const raw = Array.isArray(value) ? value[0] : value;
  return typeof raw === "string" && INVITE_CODE.test(raw) ? raw : null;
}

/** The screens someone who isn't signed in may stay on: sign-in, and the invite they opened. */
export function openWhenSignedOut(first: string | undefined): boolean {
  return first === undefined || first === "index" || first === "join";
}

export type JoinResult =
  | { status: "waiting"; name: string }
  | { status: "refused" }
  | { status: "done"; username: string }
  | { status: "approved"; username: string; handoff_code: string };
