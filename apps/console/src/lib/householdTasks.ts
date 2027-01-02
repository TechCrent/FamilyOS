import { apiPost } from "@/lib/useApi";
import { askForm } from "@/components/ui/ask";
import { optional, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { repeatFields, repeatFromValues, repeatProblem, TASK_MAX_EVERY } from "./repeatFields";

export type HouseholdPerson = { member_id: string | null; username: string | null; name: string; staff: boolean; can_open: boolean };
export type HouseholdChoice = { id: string; name: string; people: HouseholdPerson[] };

/** Someone who can't open the app is picked by their place in the household; whoever organises it gets the task for them. */
export const personOptions = (home: HouseholdChoice) =>
  home.people.map((p) => ({ value: p.username ? `u:${p.username}` : `m:${p.member_id}`, label: p.can_open ? p.name : `${p.name} (through an organiser)` }));

export const personBody = (value: string) => (value.startsWith("m:") ? { for_member_id: value.slice(2) } : value ? { assignee: value.slice(2) } : {});

/** The "For" choice of a household's task: its people, including someone without the app. */
export const householdWhoField = (home: HouseholdChoice, name = "who", when?: (v: FormValues) => boolean): FieldSpec =>
  ({ name, label: "For (optional)", type: "select", placeholder: "Anyone who lives there", options: personOptions(home), when });

/** What is sent to make a household's task, from the answers of the form. */
export function householdBody(home: HouseholdChoice, v: FormValues, whoName = "who") {
  const repeat = repeatFromValues(v);
  return { title: text(v, "title"), description: optional(v, "description") || undefined, owner_type: "household", owner_object_id: home.id,
    ...personBody(text(v, whoName)), due_date: optional(v, "due_date") || undefined, requires_verification: Boolean(v.requires_verification), ...(repeat ? { repeat } : {}) };
}

/** A new task for a household, from the household's own page (the Tasks page folds it into "New task"). */
export async function askHouseholdTask(homes: HouseholdChoice[], onDone: () => void) {
  let home: HouseholdChoice | undefined = homes[0];
  if (homes.length > 1) {
    const picked = await askForm({ title: "Which household?", submitLabel: "Next",
      fields: [{ name: "home", label: "Household", type: "select", required: true, options: homes.map((h) => ({ value: h.id, label: h.name })) }] });
    if (!picked) return;
    home = homes.find((h) => h.id === text(picked, "home"));
  }
  if (!home) return;
  const chosen = home;
  const fields: FieldSpec[] = [
    { name: "title", label: "Title", type: "text", required: true },
    { name: "description", label: "Description (optional)", type: "textarea" },
    householdWhoField(chosen),
    { name: "due_date", label: "Due", type: "date" },
    ...repeatFields({ optional: true, max: TASK_MAX_EVERY }),
    { name: "requires_verification", label: "Someone else checks it when it's done", type: "checkbox" },
  ];
  await askForm({
    title: `New task: ${chosen.name}`, submitLabel: "Create task", fields,
    onSubmit: async (v) => {
      const problem = repeatProblem(v, { max: TASK_MAX_EVERY, start: optional(v, "due_date") });
      if (problem) throw new Error(problem);
      await apiPost("/tasks/", householdBody(chosen, v));
      onDone();
    },
  });
}
