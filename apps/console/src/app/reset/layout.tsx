import { previewMetadata } from "@/lib/preview";

export const generateMetadata = () => previewMetadata("Choose a new password", "Reset your password.");

export default function ResetLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return children;
}
