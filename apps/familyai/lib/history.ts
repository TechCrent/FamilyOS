/** The history in the side panel: Chats and Actions, under plain dates. */
export type HistoryItem = { id: string; title: string; updated_at: string; expires_at: string; kind: "chat" | "action"; outcome: string };
export type HistoryGroup = { title: string; items: HistoryItem[] };

const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** Newest first, as the server sends them, under Today, Yesterday, Previous 7 days and Earlier. */
export function byDate(items: HistoryItem[], now = new Date()): HistoryGroup[] {
  const groups: HistoryGroup[] = [];
  for (const item of items) {
    const ago = Math.round((day(now) - day(new Date(item.updated_at))) / 86400000);
    const title = ago <= 0 ? "Today" : ago === 1 ? "Yesterday" : ago <= 7 ? "Previous 7 days" : "Earlier";
    const last = groups[groups.length - 1];
    if (last?.title === title) last.items.push(item);
    else groups.push({ title, items: [item] });
  }
  return groups;
}

export const matching = (items: HistoryItem[], words: string) => {
  const want = words.toLowerCase().split(/\s+/).filter(Boolean);
  return items.filter((i) => want.every((w) => i.title.toLowerCase().includes(w)));
};
