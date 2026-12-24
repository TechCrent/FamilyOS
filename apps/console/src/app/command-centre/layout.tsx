import { AppShell } from "@/components/AppShell";

export default function CommandCentreLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <AppShell>{children}</AppShell>;
}
