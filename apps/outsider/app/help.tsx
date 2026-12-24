import { Body, Screen, SectionHead } from "@/design/ui";

function Para({ children }: { children: string }) {
  return <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginBottom: 10 }}>{children}</Body>;
}

/** Help: who to contact, and keeping the account safe. Short on purpose (circle-app wording rule). */
export default function HelpScreen() {
  return (
    <Screen back title="Help">
      <SectionHead title="Need help?" />
      <Para>Contact the family.</Para>

      <SectionHead title="Keeping your account safe" />
      <Para>Turn on two-step sign-in in Security.</Para>
      <Para>Never share your password or sign-in code.</Para>
      <Para>Lost a phone? Remove it in Security.</Para>
    </Screen>
  );
}
