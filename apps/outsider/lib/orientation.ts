import { Dimensions } from "react-native";
import * as ScreenOrientation from "expo-screen-orientation";

/**
 * Tablets turn either way; phones stay upright, as before (Batch 13.3). Checked at start-up and again
 * whenever the window changes size (a foldable opened or closed, split-screen), from its shorter side.
 */
function apply() {
  const { width, height } = Dimensions.get("window");
  const phone = Math.min(width, height) < 600;
  (phone ? ScreenOrientation.lockAsync(ScreenOrientation.OrientationLock.PORTRAIT_UP) : ScreenOrientation.unlockAsync()).catch(() => undefined);
}

export function lockPhonesUpright() {
  apply();
  Dimensions.addEventListener("change", apply);
}
