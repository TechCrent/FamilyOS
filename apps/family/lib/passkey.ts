/** Passkeys in the browser (ADR 0007). Used by the web version only. */
import { whileAsking } from "./passkeyState";
import { b64url } from "./deviceKey.web";
import type { useSession } from "./session";

type Json = Record<string, unknown>;
type Descriptor = { id: string; type: "public-key" };
export type Challenge = { challenge_id: string; options: Json };

export const passkeysWork = (): boolean => typeof window !== "undefined" && "PublicKeyCredential" in window;

function bytes(value: unknown) {
  return Uint8Array.from(atob(String(value).replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
}

const list = (value: unknown) => ((value as Descriptor[] | undefined) || []).map((d) => ({ ...d, id: bytes(d.id) }));

function plain(error: unknown): Error {
  const name = (error as { name?: string })?.name;
  if (name === "InvalidStateError") return new Error("This device already has a passkey for you. Sign in with it.");
  // Closed, timed out or refused: browsers don't say which.
  if (name === "NotAllowedError" || name === "AbortError") return new Error("The passkey wasn't used. Try again.");
  return new Error("This browser couldn't use a passkey. Update it, or try another one.");
}

export async function createPasskey({ options }: Challenge): Promise<Json> {
  try {
    const user = options.user as Json;
    const made = (await whileAsking(() => navigator.credentials.create({
      publicKey: {
        ...(options as unknown as PublicKeyCredentialCreationOptions),
        challenge: bytes(options.challenge),
        user: { id: bytes(user.id), name: String(user.name), displayName: String(user.displayName) },
        excludeCredentials: list(options.excludeCredentials),
      },
    }))) as PublicKeyCredential;
    const answer = made.response as AuthenticatorAttestationResponse;
    return { id: made.id, rawId: b64url(made.rawId), type: made.type,
      response: { clientDataJSON: b64url(answer.clientDataJSON), attestationObject: b64url(answer.attestationObject) } };
  } catch (error) {
    throw plain(error);
  }
}

export async function askPasskey({ options }: Challenge): Promise<Json> {
  try {
    const got = (await whileAsking(() => navigator.credentials.get({
      publicKey: {
        ...(options as unknown as PublicKeyCredentialRequestOptions),
        challenge: bytes(options.challenge),
        allowCredentials: list(options.allowCredentials),
      },
    }))) as PublicKeyCredential;
    const answer = got.response as AuthenticatorAssertionResponse;
    return { id: got.id, rawId: b64url(got.rawId), type: got.type,
      response: { clientDataJSON: b64url(answer.clientDataJSON), authenticatorData: b64url(answer.authenticatorData),
        signature: b64url(answer.signature), userHandle: answer.userHandle ? b64url(answer.userHandle) : null } };
  } catch (error) {
    throw plain(error);
  }
}

type Call = ReturnType<typeof useSession>["call"];

/** Asks for the passkey again: opens a locked session, and allows a sensitive change for a few minutes. */
export async function confirmWithPasskey(call: Call): Promise<void> {
  const challenge = await call<Challenge>("/family-web/confirm/options/", { method: "POST" });
  const credential = await askPasskey(challenge);
  await call("/family-web/confirm/", { method: "POST", body: JSON.stringify({ challenge_id: challenge.challenge_id, credential }) });
}
