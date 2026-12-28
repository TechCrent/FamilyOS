import Link from "next/link";
import { Lock } from "lucide-react";
import { NO_ACCESS } from "@/lib/api";
import { isTechnical, GENERIC_TEXT, OFFLINE_TEXT, isNetworkText } from "@/lib/plainError";

export function ErrorText({ children }: { children: string }) {
  if (children === NO_ACCESS) return <NoAccess />;
  const text = isNetworkText(children) ? OFFLINE_TEXT : isTechnical(children) ? GENERIC_TEXT : children;
  return <p className="ui-error" role="alert">{text}</p>;
}

/** Something the console may not open (Batch 12.2). Pages about a member's private records pass
 * `privateRecord`: those open only with the member's consent, asked for through Private access. */
export function NoAccess({ privateRecord = false }: { privateRecord?: boolean }) {
  return (
    <div className="no-access" role="alert">
      <Lock size={18} aria-hidden="true" />
      <div>
        <p>{NO_ACCESS}</p>
        {privateRecord ? <p className="muted">You can ask the member through <Link href="/command-centre/private-access">Private access</Link>.</p> : null}
      </div>
    </div>
  );
}
