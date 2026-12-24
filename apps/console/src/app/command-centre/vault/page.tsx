"use client";

/**
 * The Vault is not part of the console.
 * The console is never able to reach anyone's vault, and the steward keeps their own
 * vault in the family app. This page stays only so old links explain themselves.
 */
import { PageHeader } from "@/components/ui/PageHeader";

export default function VaultPage() {
  return (
    <div>
      <PageHeader
        title="Vault"
        intro="The Vault isn't part of the console."
        note="Each person keeps their own vault in the family app, encrypted on their own phone. Nobody can open it from the console, including through private access or a family vote."
      />
    </div>
  );
}
