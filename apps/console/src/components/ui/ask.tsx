"use client";

import { useEffect, useState } from "react";
import { Button } from "./Button";
import { Dialog } from "./Dialog";
import { FormDialog, type FormSpec, type FormValues } from "./FormDialog";
import { TextField } from "./TextField";

type Pending =
  | {
      mode: "text";
      title: string;
      label: string;
      defaultValue: string;
      allowEmpty: boolean;
      secret: boolean;
      resolve: (value: string | null) => void;
    }
  | {
      mode: "confirm";
      title: string;
      message: string;
      confirmLabel: string;
      destructive: boolean;
      resolve: (value: boolean) => void;
    }
  | {
      mode: "form";
      seq: number;
      spec: FormSpec;
      resolve: (value: FormValues | null) => void;
    };

let opener: ((pending: Pending) => void) | null = null;
let formSeq = 0;

/** One value. For several values use askForm, never a chain of askText calls. */
export function askText(
  label: string,
  options?: { title?: string; defaultValue?: string; allowEmpty?: boolean; secret?: boolean },
): Promise<string | null> {
  return new Promise((resolve) => {
    if (!opener) {
      resolve(null);
      return;
    }
    opener({
      mode: "text",
      title: options?.title || label,
      label,
      defaultValue: options?.defaultValue || "",
      allowEmpty: options?.allowEmpty ?? false,
      secret: options?.secret ?? false,
      resolve,
    });
  });
}

/**
 * Confirm an act. Pass `destructive` for anything hard to undo; the confirm button then uses
 * the danger style and should name the verb ("Remove", "Revoke").
 */
export function askConfirm(
  message: string,
  titleOrOptions: string | { title?: string; confirmLabel?: string; destructive?: boolean } = "Confirm",
): Promise<boolean> {
  const options = typeof titleOrOptions === "string" ? { title: titleOrOptions } : titleOrOptions;
  return new Promise((resolve) => {
    if (!opener) {
      resolve(false);
      return;
    }
    opener({
      mode: "confirm",
      title: options.title || "Confirm",
      message,
      confirmLabel: options.confirmLabel || "Confirm",
      destructive: Boolean(options.destructive),
      resolve,
    });
  });
}

/**
 * A whole form in one dialog. Resolves to the values when submitted (after `onSubmit`
 * succeeds, if given), or null when cancelled.
 */
export function askForm(spec: FormSpec): Promise<FormValues | null> {
  return new Promise((resolve) => {
    if (!opener) {
      resolve(null);
      return;
    }
    opener({ mode: "form", seq: ++formSeq, spec, resolve });
  });
}

export function AskHost() {
  const [pending, setPending] = useState<Pending | null>(null);
  const [value, setValue] = useState("");

  useEffect(() => {
    opener = (next) => {
      setValue(next.mode === "text" ? next.defaultValue : "");
      setPending(next);
    };
    return () => {
      opener = null;
    };
  }, []);

  function close(result: string | null | boolean | FormValues) {
    const current = pending;
    setPending(null);
    if (!current) return;
    if (current.mode === "text") current.resolve(typeof result === "string" || result === null ? result : null);
    else if (current.mode === "confirm") current.resolve(result === true);
    else current.resolve(result && typeof result === "object" ? (result as FormValues) : null);
  }

  if (pending?.mode === "form") {
    return (
      <FormDialog
        key={pending.seq}
        open
        spec={pending.spec}
        onClose={() => close(null)}
        onDone={(values) => close(values)}
      />
    );
  }

  return (
    <Dialog open={pending !== null} title={pending?.title || "Confirm"} onClose={() => close(pending?.mode === "confirm" ? false : null)}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (pending?.mode === "text" && !pending.allowEmpty && !value.trim()) return;
          close(pending?.mode === "confirm" ? true : value);
        }}
      >
        {pending?.mode === "confirm" ? <p>{pending.message}</p> : null}
        {pending?.mode === "text" ? (
          <TextField
            label={pending.label}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            type={pending.secret ? "password" : "text"}
            autoComplete={pending.secret ? "current-password" : undefined}
            autoFocus
          />
        ) : null}
        <div className="dialog-actions">
          <Button type="button" variant="secondary" onClick={() => close(pending?.mode === "confirm" ? false : null)}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant={pending?.mode === "confirm" && pending.destructive ? "destructive-solid" : "primary"}
            disabled={pending?.mode === "text" && !pending.allowEmpty && !value.trim()}
          >
            {pending?.mode === "confirm" ? pending.confirmLabel : "Continue"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
