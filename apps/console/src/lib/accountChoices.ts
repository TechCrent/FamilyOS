/** The accounts to filter money by: a multi-account as a whole, then each account inside it. The console and the family app keep the same file. */
export type Choosable = { id: string; name: string; places?: Choosable[] | null };

export function accountChoices(accounts: Choosable[] | null | undefined): { id: string; label: string }[] {
  return (accounts || []).flatMap((a) => a.places?.length
    ? [{ id: a.id, label: `${a.name} (all)` }, ...a.places.map((p) => ({ id: p.id, label: `${p.name}, in ${a.name}` }))]
    : [{ id: a.id, label: a.name }]);
}
