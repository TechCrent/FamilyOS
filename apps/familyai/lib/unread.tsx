/** FamilyAI has no notifications bell; the shared screen header asks for a count. */
export function useUnread() {
  return { count: 0, refresh: () => undefined };
}
