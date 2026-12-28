/** Web version only (passkeyAsk.web.ts): the phone app never has to sign an action with a passkey. */
export async function answerPasskey(_error: unknown, _send: unknown): Promise<Record<string, string> | null> {
  return null;
}
