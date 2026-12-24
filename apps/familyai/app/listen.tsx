import { Redirect } from "expo-router";

/** familyai://listen, opened by the wake word (stage 7d): Home, listening straight away. */
export default function Listen() {
  return <Redirect href={{ pathname: "/", params: { listen: String(Date.now()) } }} />;
}
