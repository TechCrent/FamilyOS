/** "familyai://settings/usage" and "familyai:///?chat=1" as paths inside the app; null for anything else. */
export function pathOf(url: string): string | null {
  const m = /^familyai:\/\/(.*)$/.exec(url);
  return m ? `/${m[1].replace(/^\/+/, "")}` : null;
}
