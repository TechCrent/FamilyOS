import { previewMetadata } from "@/lib/preview";

export const generateMetadata = () => previewMetadata("You're invited", "Reply to your invitation.");

export default function RsvpLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return children;
}
