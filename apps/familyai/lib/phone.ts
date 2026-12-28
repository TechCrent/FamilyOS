import { PermissionsAndroid } from "react-native";
import { PhoneActions } from "@/modules/phone-actions";
import { appsReady, loadAppPrefs } from "./useAppsPhone";
import { notificationsOn } from "./notificationsPhone";
import { replyFromNotice, type NoticePhone } from "./noticeReply";

/** What the server returns after Confirm on a phone card (stage 3F): the phone does it with its own apps. */
export type PhoneStep =
  | { do: "call"; name: string; number: string; lookup: string; finish?: boolean }
  | { do: "alarm"; hour: number; minute: number; label: string }
  | { do: "alarms"; alarms: { hour: number; minute: number }[]; label: string }
  | { do: "timer"; seconds: number; label: string }
  | { do: "calendar"; title: string; begin: number; end: number; location: string; description: string }
  | { do: "message"; app: "sms" | "whatsapp"; name: string; number: string; lookup: string; text: string; finish?: boolean }
  | { do: "maps"; place: string }
  | { do: "search"; query: string; site: "web" | "youtube" }
  | { do: "email"; to: string; subject: string; body: string; finish?: boolean }
  | { do: "contact"; name: string; number: string; email: string; finish?: boolean }
  | { do: "open"; app: string }
  | { do: "panel"; panel: string }
  | { do: "use_apps"; app: string; app_name: string; goal?: string; kind?: string; fill?: string[] };

/** The family's own country code, set when the app is built (docs/setup/region.md). */
const HOME_DIAL_CODE = (process.env.EXPO_PUBLIC_HOME_DIAL_CODE || "").replace(/\D/g, "");

/** For WhatsApp, digits with the country code: a local number (0...) gets the family's own, if set (as on the server). */
export function international(value: string): string {
  let d = value.replace(/\D/g, "");
  if (value.trim().startsWith("00")) d = d.slice(2);
  else if (d.startsWith("0") && HOME_DIAL_CODE) d = HOME_DIAL_CODE + d.slice(1);
  return d;
}

async function fromPhoneContacts(name: string): Promise<string> {
  const P = PermissionsAndroid.PERMISSIONS.READ_CONTACTS;
  if (!(await PermissionsAndroid.check(P))) {
    const answer = await PermissionsAndroid.request(P, {
      title: "Look in your contacts?",
      message: `${name} isn't in the family app. FamilyAI can look for the number in this phone's contacts.`,
      buttonPositive: "Allow",
      buttonNegative: "Not now",
    });
    if (answer !== PermissionsAndroid.RESULTS.GRANTED) throw new Error(`${name} isn't in the family app, and FamilyAI may not look in your phone's contacts.`);
  }
  return (await PhoneActions!.findContact(name)).number;
}

/** Easy mode: the phone presses the last button itself (Send, Save), with FamilyAI's accessibility service. It
 * needs "Use other apps" turned on; without it, or if the button isn't found, the person presses it as before. */
async function finishWith(button: "send" | "save", app: "whatsapp" | "sms" | "email" | "contact", words: string, opened: string): Promise<string> {
  const ask = `${opened}. Press ${button === "send" ? "Send" : "Save"}.`;
  const P = PhoneActions!;
  const prefs = await loadAppPrefs();
  // A line of what was asked for must be on the screen, so another draft in front is never sent.
  const proof = words.trim().split("\n")[0].slice(0, 40).trim();
  if (!proof || !P.pressOnce || !prefs.enabled || !appsReady()) return ask;
  try {
    return await P.pressOnce(button, app, proof, prefs.blocked);
  } catch {
    return ask;
  }
}

async function mayCall(): Promise<boolean> {
  const P = PermissionsAndroid.PERMISSIONS.CALL_PHONE;
  if (await PermissionsAndroid.check(P)) return true;
  const answer = await PermissionsAndroid.request(P, {
    title: "Place calls for you?",
    message: "In Easy mode FamilyAI can place a call without you pressing Call.",
    buttonPositive: "Allow",
    buttonNegative: "Not now",
  });
  return answer === PermissionsAndroid.RESULTS.GRANTED;
}

const noticePhone = (): NoticePhone => ({
  access: () => Boolean(notificationsOn() && PhoneActions?.notificationAccess?.() && PhoneActions.noticeChats),
  chats: (app) => PhoneActions!.noticeChats(app),
  reply: (key, text) => PhoneActions!.noticeReply(key, text),
});

/** Does the step; returns what happened in a few words, or throws with a plain reason. */
export async function doPhoneStep(step: PhoneStep): Promise<string> {
  if (!PhoneActions) throw new Error("This version of FamilyAI can't do that. Update it.");
  switch (step.do) {
    case "call": {
      const number = step.number || (await fromPhoneContacts(step.lookup));
      if (step.finish && PhoneActions.callNow && (await mayCall())) return PhoneActions.callNow(number);
      return PhoneActions.dial(number);
    }
    case "alarm":
      return PhoneActions.alarm(step.hour, step.minute, step.label);
    case "alarms":
      return PhoneActions.alarms(step.alarms.map((a) => a.hour), step.alarms.map((a) => a.minute), step.label);
    case "timer":
      return PhoneActions.timer(step.seconds, step.label);
    case "calendar":
      return PhoneActions.calendar(step.title, step.begin, step.end, step.location, step.description);
    case "message": {
      const number = step.number || (await fromPhoneContacts(step.lookup));
      // A message notice with a reply box is answered there, without opening the app (the chat must match exactly).
      const sent = await replyFromNotice(noticePhone(), step.app, { name: step.name, lookup: step.lookup, number }, step.text);
      if (sent) return sent;
      const opened = await (step.app === "whatsapp"
        ? PhoneActions.whatsapp(step.number ? number : international(number), step.text)
        : PhoneActions.sms(number, step.text));
      return step.finish ? finishWith("send", step.app, step.text, "Message ready") : opened;
    }
    case "maps":
      return PhoneActions.maps(step.place);
    case "search":
      return PhoneActions.webSearch(step.query, step.site);
    case "email": {
      const opened = await PhoneActions.email(step.to, step.subject, step.body);
      return step.finish ? finishWith("send", "email", step.subject || step.to, "Email ready") : opened;
    }
    case "contact": {
      const opened = await PhoneActions.addContact(step.name, step.number, step.email);
      return step.finish ? finishWith("save", "contact", step.name, "Contact ready") : opened;
    }
    case "open":
      return PhoneActions.openApp(step.app, (await loadAppPrefs()).blocked);
    case "panel":
      return PhoneActions.openPanel(step.panel);
    case "use_apps":
      throw new Error("This runs as a task.");
  }
}
