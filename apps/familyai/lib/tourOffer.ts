import * as SecureStore from "expo-secure-store";

/** Whether this phone has offered the tutorial yet. It is forgotten when FamilyAI is unlinked, so the next person to
 * link it is offered it too. */
export const TOUR_SEEN = "familyai.tour.seen.v1";

export { offerNow } from "./tourRule";

export const loadTourSeen = async () => (await SecureStore.getItemAsync(TOUR_SEEN).catch(() => "1")) === "1";
export const saveTourSeen = () => SecureStore.setItemAsync(TOUR_SEEN, "1").catch(() => undefined);
export const forgetTourSeen = () => SecureStore.deleteItemAsync(TOUR_SEEN).catch(() => undefined);
