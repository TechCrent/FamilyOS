import { requireOptionalNativeModule } from "expo-modules-core";

/** `at` is in milliseconds; `link` is the address in this app that a tap opens. */
export type Ring = { key: string; at: number; text: string; place: string; link: string };

/** `covers`: a ringing reminder may fill the screen even while the phone is in use. */
export type AlarmSettings = { on: boolean; sound: string; covers: boolean };

type ReminderAlarm = {
  /** Everything that should ring from now on, as JSON; whatever was set before is replaced. */
  set(rings: string): number;
  /** Signed out: nothing rings any more. */
  clear(): void;
  settings(): AlarmSettings;
  turn(on: boolean): AlarmSettings;
  /** Opens the phone's own list of alarm sounds. */
  chooseSound(): Promise<AlarmSettings>;
  /** Opens the phone's page for covering the screen. */
  allowCover(): void;
};

/** The app's own Android module (android/.../Rings.kt); null on iPhone, in a browser or in an older build. */
export const ReminderAlarm = requireOptionalNativeModule<ReminderAlarm>("ReminderAlarm");
