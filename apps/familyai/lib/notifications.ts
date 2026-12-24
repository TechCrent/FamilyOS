import { isSecret } from "./texts.ts";

/**
 * Stage 7a, part 2: other apps' notifications, sent with a question only when the AI asked for them, and only from
 * the apps the person chose. The phone never keeps codes or passwords (NotificationRules.kt); they are dropped again
 * here and on the server (phone_notifications.py).
 */
export type PhoneNotification = { app: string; pkg: string; who: string; text: string; at: number };
export type NotificationQuery = { app: string; who: string; hours: number; chosen?: boolean };
export type PhoneApp = { pkg: string; name: string };

export const MAX_NOTIFICATIONS = 200;
const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/** "whatsapp" finds WhatsApp and WhatsApp Business; "gmail" finds Gmail. */
const isApp = (name: string, asked: string) => {
  const a = plain(name), b = plain(asked);
  return a === b || a.replace(/ /g, "").includes(b.replace(/ /g, "")) || (a.length > 3 && b.includes(a));
};

/** Every word of the name somewhere in who it's from or what it says. */
const about = (n: PhoneNotification, who: string) => {
  const hay = ` ${plain(`${n.who} ${n.text}`)}`;
  return plain(who).split(" ").every((w) => hay.includes(` ${w}`));
};

/** What may leave the phone for this question: newest first, at most 200, each cut to 400 characters. */
export function notificationsToSend(raw: PhoneNotification[], q: NotificationQuery, now = Date.now()) {
  const since = now - Math.min(Math.max(q.hours || 24, 1), 24) * 3600 * 1000;
  return raw
    .filter((n) => n.at >= since && (n.who || n.text) && !isSecret(`${n.who} ${n.text}`)
      && (!q.app || isApp(n.app, q.app)) && (!q.who || about(n, q.who)))
    .sort((a, b) => b.at - a.at)
    .slice(0, MAX_NOTIFICATIONS)
    .map((n) => ({ app: n.app.slice(0, 60), who: n.who.slice(0, 80), at: n.at, text: n.text.slice(0, 400) }));
}

/** Whether the app the question names is one the person chose. */
export const appIsChosen = (asked: string, chosen: PhoneApp[]) => !asked || chosen.some((a) => isApp(a.name, asked));

/**
 * Apps people are likely to have (add your country's banks, shops and mobile money here), so the choosing
 * screen is in order and the useful ones are suggested. Any other app on the phone is listed too, under "Other apps".
 */
export type AppGroup = { id: string; title: string; suggested: boolean; apps: string[] };
export const APP_GROUPS: AppGroup[] = [
  { id: "chats", title: "Messages and calls", suggested: true, apps: [
    "com.whatsapp", "com.whatsapp.w4b", "org.telegram.messenger", "org.telegram.messenger.web", "org.thunderdog.challegram",
    "com.facebook.orca", "com.facebook.mlite", "org.thoughtcrime.securesms", "com.google.android.apps.messaging",
    "com.samsung.android.messaging", "com.android.mms", "com.google.android.apps.tachyon", "com.viber.voip",
    "com.imo.android.imoim", "com.snapchat.android", "com.discord", "com.tencent.mm", "jp.naver.line.android",
    "com.kakao.talk", "com.skype.raider", "com.truecaller", "com.google.android.dialer", "com.samsung.android.dialer"] },
  { id: "work", title: "Email, work and school", suggested: true, apps: [
    "com.google.android.gm", "com.microsoft.office.outlook", "com.yahoo.mobile.client.android.mail", "ch.protonmail.android",
    "com.samsung.android.email.provider", "com.Slack", "com.microsoft.teams", "us.zoom.videomeetings",
    "com.google.android.apps.meetings", "com.google.android.calendar", "com.samsung.android.calendar", "com.cron.calendar",
    "com.samsung.android.app.reminder", "com.todoist", "com.ticktick.task", "com.trello", "com.asana.app",
    "co.mangotechnologies.clickup", "notion.id", "com.github.android", "com.google.android.apps.classroom",
    "com.moodle.moodlemobile"] },
  { id: "money", title: "Banks and mobile money", suggested: true, apps: [
    "com.mtngh.mymtn", "com.myvodafone.app", "com.hubtel.hcb", "ma.bits.ghipss_wallet_customer", "com.app.ecobank",
    "com.modefin.gcbui", "com.mobile.omnibsic", "com.fidelity.mobile", "com.xnett.fasyl.adb.mobilebanking",
    "com.affinityafrica.app", "com.achieve.app", "com.chippercash", "com.eversendapp", "com.transferwise.android",
    "com.paypal.android.p2pmobile", "com.revolut.revolut", "africa.ic.wealthmobile"] },
  { id: "orders", title: "Deliveries, rides and shopping", suggested: true, apps: [
    "ee.mtakso.client", "com.bolt.deliveryclient", "com.ubercab", "com.ubercab.eats", "sinet.startup.inDriver",
    "com.yandex.yango", "com.glovo", "com.jumia.android", "com.amazon.mShop.android.shopping", "com.einnovation.temu",
    "com.zzkko", "com.alibaba.aliexpresshd", "com.taobao.taobao", "com.xunmeng.pinduoduo", "com.ebay.mobile",
  ] },
  { id: "social", title: "Social", suggested: false, apps: [
    "com.facebook.katana", "com.facebook.lite", "com.instagram.android", "com.instagram.barcelona", "com.twitter.android",
    "com.zhiliaoapp.musically", "com.linkedin.android", "com.reddit.frontpage", "com.pinterest", "com.tinder",
    "com.google.android.youtube"] },
  { id: "trading", title: "Trading and crypto", suggested: false, apps: [
    "com.binance.dev", "com.bybit.app", "com.kubi.kucoin", "com.okinc.okex.gp", "com.bitget.exchange", "com.mexcpro.client",
    "com.coinbase.android", "com.kraken.invest.app", "com.coinmarketcap.android", "io.metamask", "app.phantom",
    "com.exness.android.pa", "net.metaquotes.metatrader5", "com.tradingview.tradingviewapp", "com.invest.bamboo",
    "com.rise.mobile", "com.stash.mobile", "pi.browser"] },
];

export type ShownGroup = { id: string; title: string; apps: PhoneApp[] };

/** The phone's own apps in those groups, by name; what isn't known comes last. Empty groups are left out. */
export function groupApps(installed: PhoneApp[]): ShownGroup[] {
  const by = new Map(installed.map((a) => [a.pkg, a]));
  const name = (a: PhoneApp, b: PhoneApp) => a.name.localeCompare(b.name);
  const groups: ShownGroup[] = APP_GROUPS.map((g) => ({ id: g.id, title: g.title,
    apps: g.apps.flatMap((p) => by.get(p) || []).sort(name) }));
  const known = new Set(APP_GROUPS.flatMap((g) => g.apps));
  groups.push({ id: "other", title: "Other apps", apps: installed.filter((a) => !known.has(a.pkg)).sort(name) });
  return groups.filter((g) => g.apps.length);
}

/** What is ticked the first time the switch is turned on; the person sees the list and changes it. */
export const suggestedApps = (installed: PhoneApp[]) => {
  const good = new Set(APP_GROUPS.filter((g) => g.suggested).flatMap((g) => g.apps));
  return installed.filter((a) => good.has(a.pkg)).map((a) => a.pkg);
};
