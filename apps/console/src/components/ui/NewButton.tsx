import { Plus } from "lucide-react";
import { Button } from "./Button";

/**
 * Starts a new record: the green action at the top of its page.
 */
export function NewButton({ onClick, children }: { onClick: () => void; children: string }) {
  return (
    <Button type="button" onClick={onClick}>
      <Plus size={16} aria-hidden="true" />
      {children}
    </Button>
  );
}
