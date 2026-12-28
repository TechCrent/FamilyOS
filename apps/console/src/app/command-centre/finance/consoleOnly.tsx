"use client";

import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { text } from "@/components/ui/FormDialog";
import { addEach, usePersonNames } from "@/lib/addMany";
import { send, type Act, type ConsoleOnly } from "./lib";
import { LEVELS } from "./permissions";

/** On a fund nobody else can use yet: says so, and offers to give people access, whoever holds the console first. */
export function ConsoleOnlyNote({ base, name, first, act }: { base: string; name: string; first: ConsoleOnly["first"]; act: Act }) {
  const personName = usePersonNames("username");
  function give() {
    void askForm({
      title: `Give access to ${name}`,
      submitLabel: "Give access",
      fields: [
        { name: "usernames", label: "Who", type: "people", valueKey: "username", required: true, defaultValue: first ? [first.username] : [] },
        { name: "level", label: "What they can do", type: "select", options: LEVELS, defaultValue: "manage", required: true },
        { name: "reason", label: "Why", type: "textarea", required: true, defaultValue: "New fund" },
      ],
      onSubmit: (v) => act(() => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName,
        (username) => send(`${base}/grants/`, "POST", { username, level: text(v, "level"), reason: text(v, "reason") })), "Access given"),
    });
  }
  return (
    <Notice>
      <span>Only the console can manage this fund so far. </span>
      <Button type="button" variant="secondary" size="small" onClick={give}>Give access</Button>
    </Notice>
  );
}
