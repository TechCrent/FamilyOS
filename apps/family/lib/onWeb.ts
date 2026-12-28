import { Platform } from "react-native";

/** The web version leaves out the vault, app updates and the link to the FamilyAI app (ADR 0007). */
export const ON_WEB = Platform.OS === "web";

/** The widest the app gets on a big screen (public/index.html). */
export const WEB_WIDTH = 1280;
