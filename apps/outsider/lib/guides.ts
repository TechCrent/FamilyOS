/** Circle's guides: how to do each thing, button by button, in few words (see the family app's guides.ts). */
import type { Guide, TourStep } from "./tour";

export type GuideArea = { id: string; label: string; meta: string; needs?: string; guides: Guide[] };

type Extra = Pick<TourStep, "go" | "needs" | "none">;
const tap = (label: string, text = `Tap ${label}.`, extra: Extra = {}): TourStep => ({ target: `tap:${label}`, text, press: true, ...extra });
const field = (label: string, text: string): TourStep => ({ target: `field:${label}`, text });
const see = (target: string, text: string): TourStep => ({ target, text });
const end = (label: string, text = `Then tap ${label}. That's it.`): TourStep => ({ target: `tap:${label}`, text });

const tab = (name: string, label: string): TourStep => ({ go: "/home", target: `tab.${name}`, text: `Tap ${label}.`, press: true });

export const GUIDE_AREAS: GuideArea[] = [
  { id: "shared", label: "Shared", meta: "", guides: [
    { id: "open", title: "Open something shared", words: "business fund see", steps: [
      tab("shared", "Shared"),
      { target: "row", text: "Tap one to open it.", press: true, none: "Nothing is shared yet." },
    ] },
  ] },
  { id: "messages", label: "Messages", meta: "", needs: "messages", guides: [
    { id: "new", title: "Send a message", words: "chat write", steps: [
      tab("messages", "Messages"),
      tap("New message"),
      see("sheet", "Tap a name. The chat opens."),
    ] },
    { id: "photo", title: "Send a photo or voice note", words: "picture file record", steps: [
      tab("messages", "Messages"),
      { target: "row", text: "Tap a chat.", press: true, none: "No chats yet." },
      see("chat.mic", "Hold to record. Let go to send."),
      tap("Send a photo or file"),
      see("sheet", "Choose a photo or a file."),
    ] },
  ] },
  { id: "inbox", label: "Notifications", meta: "", guides: [
    { id: "read", title: "Read what's new", words: "alerts inbox unread clear", steps: [
      tab("notifications", "Inbox"),
      field("Read or unread", "Show only what's new."),
      see("row", "Tap one to open it."),
      end("Mark all read", "Or clear them all."),
    ] },
    { id: "quiet", title: "Set quiet hours", words: "mute silent night", steps: [
      tab("me", "Me"),
      tap("Notifications"),
      field("Quiet hours", "Turn this on, then choose the times."),
    ] },
  ] },
  { id: "me", label: "Me", meta: "", guides: [
    { id: "profile", title: "Change your photo, phone or email", words: "picture number", steps: [
      tab("me", "Me"),
      tap("Profile"),
      see("tap:Add a photo|tap:Change photo", "Your photo."),
      field("Phone", "Your number."),
      field("Email", "Your email."),
      end("Save"),
    ] },
    { id: "password", title: "Change your password", words: "sign in security", steps: [
      tab("me", "Me"),
      tap("Change password"),
      field("Current password", "Your password now."),
      field("New password", "The new one."),
      field("New password again", "Once more."),
      end("Change password"),
    ] },
    { id: "phone", title: "Remove a lost phone", words: "stolen device", steps: [
      tab("me", "Me"),
      tap("Security"),
      see("security.phones", "Tap the lost phone, then Remove this phone."),
    ] },
    { id: "look", title: "Change light or dark", words: "theme", steps: [tab("me", "Me"), field("Appearance", "Choose one.")] },
    { id: "update", title: "Update the app", words: "new version install upgrade", steps: [
      tab("me", "Me"),
      tap("App update"),
      end("Check for updates|tap:Check again|tap:Update|tap:Install|tap:Open settings|tap:Carry on|tap:Cancel", "If there's a newer version, tap Update, then Install."),
    ] },
    { id: "out", title: "Sign out", words: "leave", steps: [tab("me", "Me"), end("Sign out", "Tap here.")] },
  ] },
];
