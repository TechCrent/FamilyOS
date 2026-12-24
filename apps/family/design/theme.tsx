import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { Appearance, type ColorSchemeName } from "react-native";
import * as SecureStore from "expo-secure-store";
import { themes, type ThemeName, type ThemeTokens } from "./tokens";

export type Preference = "system" | ThemeName;

type ThemeContextValue = {
  colors: ThemeTokens;
  preference: Preference;
  setPreference: (preference: Preference) => void;
  setAccount: (username: string | null) => void;
};

const ThemeContext = createContext<ThemeContextValue | null>(null);

/** SecureStore keys may only contain letters, digits, ".", "-", and "_". */
function storageKey(username: string) {
  return `fos.appearance.v1.${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;
}

function resolve(preference: Preference, scheme: ColorSchemeName): ThemeName {
  if (preference === "light" || preference === "dark" || preference === "gray") return preference;
  return scheme === "dark" ? "dark" : "light";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<string | null>(null);
  const [preference, setPreferenceState] = useState<Preference>("system");
  const [scheme, setScheme] = useState<ColorSchemeName>(Appearance.getColorScheme());

  useEffect(() => {
    const subscription = Appearance.addChangeListener(({ colorScheme }) => setScheme(colorScheme));
    return () => subscription.remove();
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (!account) {
      setPreferenceState("system");
      return;
    }
    SecureStore.getItemAsync(storageKey(account))
      .then((raw) => {
        if (cancelled || !raw) return;
        const parsed = JSON.parse(raw) as { preference?: string };
        if (
          parsed.preference === "system" ||
          parsed.preference === "light" ||
          parsed.preference === "dark" ||
          parsed.preference === "gray"
        ) {
          setPreferenceState(parsed.preference);
        }
      })
      .catch(() => {
        if (!cancelled) setPreferenceState("system");
      });
    return () => {
      cancelled = true;
    };
  }, [account]);

  const setPreference = useCallback(
    (next: Preference) => {
      setPreferenceState(next);
      if (!account) return;
      SecureStore.setItemAsync(
        storageKey(account),
        JSON.stringify({ version: 1, preference: next }),
      ).catch(() => undefined);
    },
    [account],
  );

  const colors = themes[resolve(preference, scheme)];
  const value = useMemo(
    () => ({ colors, preference, setPreference, setAccount }),
    [colors, preference, setPreference],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const value = useContext(ThemeContext);
  if (!value) throw new Error("ThemeProvider is missing");
  return value;
}
