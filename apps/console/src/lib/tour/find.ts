/**
 * Finds the part of the page a tutorial step points at, by the words the person sees:
 *   tap:New task      a button, link, tab or menu item with that label
 *   field:Due         a form field with that label
 *   row               the first record in the list
 *   anything else     a CSS selector
 * "a|b" means either one; a trailing * matches the start of a label. While a dialog is open only it is searched.
 */

const FRONT = ".ui-dialog, .shell-sheet";
const clean = (text: string | null | undefined) => (text || "").replace(/\s+/g, " ").trim();

export function onScreen(el: Element): boolean {
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
}

/** The dialog in front, if one is open. */
export function frontDialog(): HTMLElement | null {
  const all = Array.from(document.querySelectorAll<HTMLElement>(FRONT)).filter(onScreen);
  return all[all.length - 1] || null;
}

export function dialogCount(): number {
  return Array.from(document.querySelectorAll(FRONT)).filter(onScreen).length;
}

/** Close the dialog in front the way a person would: its own Cancel or Close button. */
export function closeFrontDialog(): boolean {
  const front = frontDialog();
  const button = front && Array.from(front.querySelectorAll<HTMLElement>("button")).find((b) => /^(cancel|close)/i.test(clean(b.getAttribute("aria-label") || b.textContent)));
  button?.click();
  return Boolean(button);
}

/** A menu link inside a folded group: unfold the group, so the link can be shown where it really is. */
export function unfoldMenuFor(target: string): void {
  if (!target.includes("nav:")) return;
  const link = document.querySelector(target.split(",")[0]);
  const group = link?.closest(".nav-group")?.querySelector<HTMLElement>('.nav-label[aria-expanded="false"]');
  if (group && onScreen(group)) group.click();
}

/** The words of a label without what is typed or chosen in it, or its help line. */
function labelWords(label: Element): string {
  const copy = label.cloneNode(true) as Element;
  copy.querySelectorAll("select, input, textarea, button, .muted, .ui-error, .small").forEach((part) => part.remove());
  return clean(copy.textContent).replace(/ \(required\)$/, "");
}

function matcher(wanted: string): (text: string) => boolean {
  if (wanted.endsWith("*")) return (text) => text.startsWith(wanted.slice(0, -1));
  return (text) => text === wanted;
}

function findOne(target: string, scope: ParentNode): HTMLElement | null {
  const first = (selector: string, test: (el: HTMLElement) => boolean = () => true) =>
    Array.from(scope.querySelectorAll<HTMLElement>(selector)).find((el) => onScreen(el) && test(el)) || null;
  const [, kind, wanted] = /^(tap|field):(.+)$/.exec(target) || [];
  if (kind === "tap") {
    const is = matcher(wanted);
    return first('button, a, [role="tab"], [role="menuitem"], summary', (el) => is(clean(el.getAttribute("aria-label"))) || is(clean(el.textContent)) || is(clean(el.textContent).replace(/\d+$/, ""))); // a tab's count
  }
  if (kind === "field") {
    const is = matcher(wanted);
    const label = first("label, legend", (el) => is(labelWords(el)));
    if (label) return label.closest<HTMLElement>(".ui-field, fieldset") || (label.querySelector("input, select, textarea") ? label : label.parentElement);
    return first("[aria-label]", (el) => is(clean(el.getAttribute("aria-label"))));
  }
  if (target === "row") return first(".record-row, .record-list button") || first("tbody tr button, tbody tr a") || first("tbody tr");
  try {
    return first(target);
  } catch {
    return null;
  }
}

export function findPart(target: string): HTMLElement | null {
  // Words are only looked for in the page itself (the menu has some of the same words), or in the dialog in front.
  const front = frontDialog();
  const page = front || document.querySelector("main") || document;
  for (const one of target.split("|")) {
    const named = /^(tap|field):|^row$/.test(one);
    const found = findOne(one, named ? page : front || document);
    if (found) return found;
  }
  return null;
}
