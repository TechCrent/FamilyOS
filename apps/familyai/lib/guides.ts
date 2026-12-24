/**
 * FamilyAI's guides: how to do each thing, button by button (see the family app's guides.ts for how targets are
 * named). Nothing here presses anything that sends, deletes, unlinks or changes a setting.
 */
import type { Guide, TourStep } from "./tour";

export type GuideArea = { id: string; label: string; meta: string; needs?: string; guides: Guide[] };

type Extra = Pick<TourStep, "go" | "needs" | "none">;
const tap = (label: string, text = `Tap ${label}.`, extra: Extra = {}): TourStep => ({ target: `tap:${label}`, text, press: true, ...extra });
const field = (label: string, text: string): TourStep => ({ target: `field:${label}`, text });
const see = (target: string, text: string): TourStep => ({ target, text });
const end = (label: string, text = `Then tap ${label}. That's it.`): TourStep => ({ target: `tap:${label}`, text });

const settings = (label: string): TourStep[] => [
  { go: "/", target: "chat.menu", text: "Tap the menu.", press: true },
  tap("Settings", "Tap your name, at the bottom."),
  tap(label),
];

export const GUIDE_AREAS: GuideArea[] = [
  {
    id: "ask", label: "Asking", meta: "Questions, actions and past chats",
    guides: [
      { id: "question", title: "Ask a question", words: "type chat", steps: [
        { go: "/", target: "tap:Chat", text: "Chat answers questions about your family's records." },
        see("chat.box", "Type your question here."),
        see("chat.go", "This becomes Send as you type. Tap it."),
      ] },
      { id: "action", title: "Get something done", words: "action create task send money do", steps: [
        { go: "/", target: "tap:Action", text: "Choose Action when you want something done." },
        see("chat.box", "Say what you want, such as “Create a task to call the plumber”."),
        see("chat.go", "Tap to send. You see what it will do, and confirm first."),
      ] },
      { id: "old", title: "Find an old chat", words: "history search delete", steps: [
        { go: "/", target: "chat.menu", text: "Tap the menu.", press: true },
        see("chat.search", "Type a word from it."),
        see("tap:New chat", "Start a new chat here."),
        field("History", "Or tap a chat to carry on. Hold it to delete it."),
      ] },
    ],
  },
  {
    id: "voice", label: "Talking", meta: "Voice, Live and the wake word",
    guides: [
      { id: "talk", title: "Ask by voice", words: "microphone speak", steps: [
        { go: "/", target: "chat.mic", text: "Hold this and talk. Let go to send. Or tap it once." },
        see("chat.go", "For a spoken conversation, tap this instead. It's Live."),
      ] },
      { id: "voice", title: "Choose the voice", words: "male female speed sound download", steps: [
        ...settings("Voice"),
        see("tap:Download voice files", "Download the voice files first."),
        field("Speak replies", "Have answers read aloud."),
        field("Voice", "Choose a voice."),
        field("Speed", "And how fast it speaks."),
        see("tap:Play a sample", "Tap to hear it."),
      ] },
      { id: "wake", title: "Start by saying “FamilyAI”", words: "wake word hands free listen", steps: [
        ...settings("Wake word"),
        field("Start when I say*", "Turn this on. Then just say “FamilyAI”."),
        field("How easily it wakes", "Lower if it wakes by mistake. Higher if it misses you."),
        see("tap:Buttons", "Open it with the phone's buttons instead."),
      ] },
    ],
  },
  {
    id: "use", label: "What it can use", meta: "Texts, calls, notifications and apps",
    guides: [
      { id: "texts", title: "Let it read your texts", words: "sms messages", steps: [...settings("Your texts"), field("Read my texts", "Turn this on. Android asks you to allow it.")] },
      { id: "calls", title: "Let it see your calls", words: "phone history", steps: [...settings("Your calls"), field("Look in my call history", "Turn this on. Android asks you to allow it.")] },
      { id: "notes", title: "Let it read your notifications", words: "whatsapp alerts", steps: [...settings("Your notifications"), field("Read my notifications", "Turn this on, allow it in Android, then choose the apps.")] },
      { id: "apps", title: "Let it use other apps", words: "tap type control phone", steps: [...settings("Use other apps"), field("Tap and type in apps for me", "Turn this on, allow it in Android, then choose the apps.")] },
      { id: "easy", title: "Set everything up at once", words: "easy mode simple", steps: [...settings("Easy mode"), field("Easy mode", "Turn this on and follow the steps.")] },
    ],
  },
  {
    id: "helping", label: "Memory and reminders", meta: "What it remembers, and your briefing",
    guides: [
      { id: "memory", title: "Tell it something to remember", words: "forget delete about me", steps: [
        ...settings("Memory"),
        field("Remember things I tell you", "Turn this on."),
        tap("Add", "Tap Add.", { none: "Turn Memory on first. Then Add shows here." }),
        field("About you", "Write what it should know."),
        end("Save"),
      ] },
      { id: "briefing", title: "Get a daily briefing", words: "morning summary time", steps: [
        ...settings("Briefing and reminders"),
        field("Send me a daily briefing", "Turn this on."),
        field("Time", "Choose when it comes."),
      ] },
      { id: "reminders", title: "Ask for reminders", words: "remind me alarm", steps: [
        ...settings("Briefing and reminders"),
        field("Let me ask for reminders", "Turn this on."),
        { go: "/", target: "chat.box", text: "Then say “Remind me to call Dad at six”." },
      ] },
    ],
  },
  {
    id: "settings", label: "Settings", meta: "Usage, notification bar and unlinking",
    guides: [
      { id: "usage", title: "See how much you've used", words: "limit questions left month", steps: [
        ...settings("Usage*").slice(0, 2),
        see("settings.usage", "Your month so far, and questions left today. Tap for more."),
      ] },
      { id: "bar", title: "Keep it in the notification bar", words: "always hide pause", steps: [
        ...settings("Usage*").slice(0, 2),
        field("Always in the notification bar", "On keeps it one tap away. Off hides it."),
      ] },
      { id: "may", title: "Change what it may do", words: "permission allow stop", steps: [
        ...settings("Usage*").slice(0, 2),
        see("tap:What FamilyAI may do", "Tap here. It opens in the family app."),
      ] },
      { id: "update", title: "Update FamilyAI", words: "new version install upgrade", steps: [
        ...settings("Usage*").slice(0, 2),
        tap("App update"),
        end("Check for updates|tap:Check again|tap:Update|tap:Install|tap:Open settings|tap:Carry on|tap:Cancel", "If there's a newer version, tap Update, then Install."),
      ] },
      { id: "leave", title: "Delete your questions or unlink", words: "remove sign out privacy", steps: [
        ...settings("Usage*").slice(0, 2),
        see("tap:Delete all my questions", "Delete everything you've asked."),
        see("tap:Unlink FamilyAI", "Take FamilyAI off this account."),
      ] },
    ],
  },
];
