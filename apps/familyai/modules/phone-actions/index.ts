import { requireOptionalNativeModule } from "expo-modules-core";

type EventSubscription = { remove(): void };

export type ScreenItem = { n: number; role: string; label: string; editable: boolean; password: boolean; checked: boolean | null };

export type AgentApp = { pkg: string; name: string; never: "money" | "secret" | ""; icon: string };

/** What the server says the phone should do after Confirm (stage 3F). Each returns a short line saying what happened. */
type Native = {
  findContact(name: string): Promise<{ name: string; number: string }>;
  dial(number: string): Promise<string>;
  alarms(hours: number[], minutes: number[], label: string): Promise<string>;
  alarm(hour: number, minute: number, label: string): Promise<string>;
  timer(seconds: number, label: string): Promise<string>;
  calendar(title: string, begin: number, end: number, location: string, description: string): Promise<string>;
  sms(number: string, text: string): Promise<string>;
  /** Android's own hand-overs. Each address is built on the phone from a fixed template, and opens in the phone's own app. */
  maps(place: string): Promise<string>;
  webSearch(query: string, site: string): Promise<string>;
  email(to: string, subject: string, body: string): Promise<string>;
  addContact(name: string, number: string, email: string): Promise<string>;
  /** Easy mode: places the call (needs the call permission), only while the phone is unlocked. */
  callNow(number: string): Promise<string>;
  /** Easy mode: presses Send or Save in the app that just opened, only while unlocked and never in a blocked app. */
  pressOnce?(button: "send" | "save", app: "whatsapp" | "sms" | "email" | "contact", proof: string, blocked: string[]): Promise<string>;
  /** Who each waiting message notice with a reply box is from, for one kind of app: never what they say. */
  noticeChats(app: string): Promise<{ key: string; title: string; group: boolean }[]>;
  /** Sends `text` through that notice's reply box. */
  noticeReply(key: string, text: string): Promise<string>;
  /** The installed version of an app, for remembered routes. */
  appVersion?(pkg: string): string;
  whatsapp(number: string, text: string): Promise<string>;
  /** `off`: packages the person turned off for FamilyAI. */
  openApp(app: string, off: string[]): Promise<string>;
  /** Stage 7a: texts received between two times (ms since 1970), newest first. */
  readTexts(since: number, until: number, limit: number): Promise<{ from: string; at: number; text: string }[]>;
  /** Opens the messages app at one text, found by its sender and time (within so many ms after `at`). */
  openText(from: string, at: number, within: number): Promise<string>;
  /** The name the person gave this phone, or its model. */
  phoneName(): string;
  /** Stage 7b: calls between two times (ms since 1970), newest first. */
  readCalls(since: number, until: number, limit: number): Promise<{ name: string; number: string; kind: string; at: number; seconds: number }[]>;
  /** Stage 7a, part 2: the chosen apps' notifications from the last 24 hours, newest first (codes never kept). */
  readNotifications(): Promise<{ app: string; pkg: string; who: string; text: string; at: number }[]>;
  /** `chosen`: whether apps were ever chosen (until then the app suggests some). */
  notificationPrefs(): { enabled: boolean; apps: string[]; chosen: boolean };
  setNotificationPrefs(enabled: boolean, apps: string[]): Promise<boolean>;
  clearNotifications(): Promise<boolean>;
  notificationAccess(): boolean;
  openNotificationAccess(): Promise<string>;
  appsForNotifications(): Promise<{ pkg: string; name: string }[]>;
  /** Stage 7c: FamilyAI's accessibility service. agentReady is false until the person turns it on in Android. */
  /** Every app with an icon; `never` is why it is always off, or "". Read on the phone only. */
  appsForAgent(): Promise<AgentApp[]>;
  agentReady(): boolean;
  openAgentSettings(): Promise<string>;
  agentStart(blocked: string[]): Promise<string>;
  agentRead(): Promise<{ package: string; elements: ScreenItem[]; left?: boolean }>;
  agentAct(kind: string, n: number, text: string, direction: string, final: boolean): Promise<string>;
  agentAsk(question: string, seconds: number): Promise<string>;
  /** The floating panel over the app in front, showing the chat's newest answer. */
  agentShow(): Promise<string>;
  agentEnd(): Promise<string>;
  openPanel(panel: string): Promise<string>;
  addListener(event: "onAgent", fn: (e: { kind: "stop" | "yes" | "waited"; why: string }) => void): EventSubscription;
};

export const PhoneActions = requireOptionalNativeModule<Native>("PhoneActions");
