import { apiUpload } from "./api";
import { appendFile } from "./formFile";

/** `key` names the item for its whole life in the preview, so a retry reuses its send id. */
export type Outbound = { uri: string; name: string; type: string; caption: string; key?: string };

type Session = { token?: string | null; familyGroupId?: string | null } | null | undefined;
type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/**
 * Send photos or files into a chat, one message each with its own
 * caption, as WhatsApp does. Each file is stored in Documents on the chat first, then posted; the
 * caption's @mentions are read by the server. A per-send id stops a retry from posting twice.
 */
export async function sendToChat({ call, session, conversationId, items, kind, replyToId, onProgress, onItemSent }: {
  call: Call;
  session: Session;
  conversationId: string;
  items: Outbound[];
  kind: "photo" | "file";
  replyToId?: string;
  onProgress?: (done: number, total: number) => void;
  /** Told as each item goes, so the preview can drop it and a retry never sends it twice. */
  onItemSent?: (index: number) => void;
}) {
  for (let i = 0; i < items.length; i++) {
    onProgress?.(i, items.length);
    const it = items[i];
    const form = new FormData();
    await appendFile(form, "file", { uri: it.uri, name: it.name, type: it.type });
    form.append("title", it.name.replace(/\.[^.]+$/, ""));
    form.append("kind", kind);
    form.append("allow_duplicate", "true");
    const made = await apiUpload<{ document: { id: string } }>(`/documents/records/Conversation/${conversationId}/`, form, session?.token, session?.familyGroupId);
    await call(`/messages/conversations/${conversationId}/messages/`, {
      method: "POST",
      body: JSON.stringify({
        body: it.caption.trim(),
        document_ids: [made.document.id],
        // Only the first of a batch answers the message being replied to.
        reply_to: i === 0 ? replyToId : undefined,
        // The server keeps the first message for a repeated id (64 characters at most).
        client_id: it.key ? `item-${shortHash(it.key)}` : `${Date.now()}-${i}-${Math.random().toString(36).slice(2)}`,
      }),
    });
    onItemSent?.(i);
  }
  onProgress?.(items.length, items.length);
}

/** A short, stable name for a long file address (FNV-1a, two rounds). */
export function shortHash(text: string): string {
  let a = 0x811c9dc5;
  let b = 0x01000193;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 0x01000193) >>> 0;
    b = Math.imul(b ^ c, 0x5bd1e995) >>> 0;
  }
  return a.toString(36) + b.toString(36);
}
