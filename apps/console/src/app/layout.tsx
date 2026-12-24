import type { Metadata } from "next";
import Script from "next/script";
import { BLOCKING_THEME_SCRIPT } from "@/design/appearance";
import { PausedGate } from "@/components/shell/PausedGate";
import "./styles/fonts.css";
import "./globals.css";
import "./foundations.css";
import "./styles/chat.css";
import "./styles/calendar.css";
import "./styles/overlays.css";
import "./styles/people.css";
import "./styles/holdings.css";
import "./styles/cards.css";
import "./styles/setup.css";
import "./styles/ops.css";
import "./styles/safety.css";
import "./styles/tour.css";

export const metadata: Metadata = {
  title: "FamilyOS",
  description: "Private multi-family command centre",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en-GB" suppressHydrationWarning>
      <body>
        <Script id="fos-theme" strategy="beforeInteractive">
          {BLOCKING_THEME_SCRIPT}
        </Script>
        {children}
        <PausedGate />
      </body>
    </html>
  );
}
