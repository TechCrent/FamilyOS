import { Body, Screen } from "@/design/ui";

export default function TwoStepScreen() {
  return (
    <Screen back title="Two-step sign-in">
      <Body tone="secondary">This isn't available on the web. You sign in here with your passkey.</Body>
    </Screen>
  );
}
