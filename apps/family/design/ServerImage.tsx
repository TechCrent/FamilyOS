import { Image, View, type ImageProps, type ImageStyle, type StyleProp } from "react-native";
import { useFileUrl } from "@/lib/useFileUrl";
import { useTheme } from "./theme";

/** A photo from the server, loaded through a short-lived link (§3b); a plain box until it's ready. */
export function ServerImage({ path, style, ...rest }: { path: string; style?: StyleProp<ImageStyle> } & Omit<ImageProps, "source" | "style">) {
  const url = useFileUrl(path);
  const { colors } = useTheme();
  if (!url) return <View style={[{ backgroundColor: colors["surface-2"] }, style as object]} />;
  return <Image source={{ uri: url }} style={style} {...rest} />;
}
