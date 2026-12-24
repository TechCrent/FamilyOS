import { View } from "react-native";
import { Avatar } from "./Avatar";
import { ServerImage } from "./ServerImage";
import { initialsOf, photoPath, type MyProfile } from "@/lib/circle";
import { useSession } from "@/lib/session";

/** Their photo if they've added one, otherwise their initials, in a circle. */
export function ProfilePhoto({ profile, size = 56 }: { profile: MyProfile | null | undefined; size?: number }) {
  const { session } = useSession();
  const path = photoPath(profile);
  if (!path) return <Avatar letters={initialsOf(profile?.name || session?.username || "")} size={size} />;
  return (
    <View accessibilityElementsHidden importantForAccessibility="no" style={{ width: size, height: size, borderRadius: size / 2, overflow: "hidden" }}>
      <ServerImage path={path} style={{ width: size, height: size }} />
    </View>
  );
}
