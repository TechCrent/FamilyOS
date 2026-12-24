import type { Conversation } from "./assistant";

/** The open conversation, shared by the full app and the floating panel (pull the panel up to expand). */
let open: Conversation | null = null;

export const openChat = () => open;
export const setOpenChat = (c: Conversation | null) => { open = c; };
