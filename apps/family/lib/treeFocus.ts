/** The person picked in the whole tree, for the focus view to centre on when it comes back. */
let picked: string | null = null;

export function setTreeFocus(id: string) {
  picked = id;
}

export function takeTreeFocus(): string | null {
  const id = picked;
  picked = null;
  return id;
}
