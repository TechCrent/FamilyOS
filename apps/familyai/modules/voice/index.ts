import { requireOptionalNativeModule } from "expo-modules-core";

/** FamilyAI's voice on the phone (stage 3E): speech to text and spoken replies, nothing sent anywhere. */
export type VoiceStatus = { ready: boolean; bytes_on_phone: number; download_bytes: number };

type Subscription = { remove(): void };

export type WakeStatus = {
  ready: boolean; running: boolean; can_open: boolean; unrestricted: boolean; download_bytes: number;
  voice_ready: boolean; voice_bytes: number; voice_samples: number; voice_set: boolean;
  /** How many of the person's own ways of saying the name it has learned. */
  personal: number;
  /** Newest first: "<ms> heard" or "<ms> nomatch <score>". */
  events: string[];
  /** Pressing power or volume 3 times opens the panel. */
  buttons: boolean;
  /** How it heard the person say the name, readable ("FAMILY AI"). */
  learned: string[];
};

type Native = {
  /** A light touch feedback (follows the phone's own setting). */
  tick?(kind: "tap" | "done"): void;
  /** Whether FamilyAI stays in the notification bar when it isn't doing anything. */
  statusKeep?(on: boolean): void;
  status(): VoiceStatus;
  download(): Promise<void>;
  cancelDownload(): void;
  deleteFiles(): Promise<void>;
  listen(): Promise<string>;
  /** C81: "mine", "other", or "" (no voice print, or too short to tell) for the last question heard. */
  lastVoice?(): string;
  stopListening(): void;
  cancelListening(): void;
  /** Resolves true when it was cut off before the end (stopped, the speaker button, talked over). */
  speak(text: string, voice: number, speed: number): Promise<boolean | null>;
  stopSpeaking(): void;
  /** Stage 7d, the wake word. */
  wakeStatus(): WakeStatus;
  downloadWake(): Promise<void>;
  wakeStart(sensitivity: number): void;
  wakeStop(): void;
  openOverlaySettings(): void;
  downloadVoiceCheck(): Promise<void>;
  /** Records one sample of the person saying the name; resolves with how many are kept (5 = voice saved). */
  addVoiceSample(): Promise<number>;
  forgetVoice(): void;
  setButtons(on: boolean): void;
  askUnrestricted(): void;
  /** The floating panel. */
  seeThrough(on: boolean): boolean;
  /** The panel has drawn: show its window (hidden since the wake opened it). */
  panelReady?(): void;
  /** The panel is going (Home, another app): hide its window before it turns solid for the full app. */
  panelGone?(): void;
  /** The keyboard's height in dp, or 0 (the see-through window isn't resized for it). */
  keyboardHeight?(): number;
  /** The screen's corner radius in dp (Android 12+), or 0 when the phone doesn't say. */
  screenCorner?(): number;
  toBack(): void;
  /** Live minimised: a green orb over other apps (needs "display over other apps"). */
  bubbleCanShow?(): boolean;
  bubbleShow?(): boolean;
  bubbleHide?(): void;
  /** The orb's light: the voice level (0..1, speech only) and whether FamilyAI is talking. */
  bubbleState?(level: number, speaking: boolean, thinking: boolean): void;
  /** Live: the owner talking over a reply stops it (fires onBargeIn). */
  bargeIn?(on: boolean): void;
  /** Words in the card beside the orb; "" hides it. With revealMs they appear over that time, as they're spoken. */
  bubbleCaption?(text: string, italic: boolean, revealMs: number, elapsedMs: number): void;
  /** Background mode (stage 9): the pill over other apps, for one conversation, and what it says. */
  pillShow?(conversation: string, text: string, working: boolean): void;
  pillSay?(text: string): void;
  /** It's over. `notify`: also a notification. True when the person has been told. */
  pillFinished?(conversation: string, text: string, notify: boolean): boolean;
  pillHide?(): void;
  /** Whether the link that opened the panel is FamilyAI's own (its `t` and `k`), not a web page's or another app's. */
  panelMine?(time: string, given: string): boolean;
  /** False: the phone is locked, so the panel mustn't open. */
  phoneUnlocked?(): Promise<boolean>;
  addListener(event: "onProgress", fn: (e: { done: number; total: number }) => void): Subscription;
  addListener(event: "onPartial", fn: (e: { text: string }) => void): Subscription;
  addListener(event: "onLevel", fn: (e: { level: number }) => void): Subscription;
  /** The microphone is really hearing now. */
  addListener(event: "onReady", fn: () => void): Subscription;
  /** The orb was tapped ("open") or dropped on the close target ("close"). */
  addListener(event: "onBargeIn", fn: () => void): Subscription;
  /** The panel left the screen (Home, another app, the screen turned off). */
  addListener(event: "onPanelGone", fn: () => void): Subscription;
  /** The pill's Cancel, after its "Cancel this?". */
  addListener(event: "onPill", fn: () => void): Subscription;
  /** Every few seconds while the pill is out, also behind other apps. */
  addListener(event: "onPillTick", fn: () => void): Subscription;
  addListener(event: "onBubble", fn: (e: { action: "open" | "close" }) => void): Subscription;
};

export const Voice = requireOptionalNativeModule<Native>("Voice");
