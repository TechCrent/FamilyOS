import Image from "next/image";

/** The logos: FamilyOS's F, or Family Circle's ring with `circle`. */
export function Mark({ size = 28, circle = false }: { size?: number; circle?: boolean }) {
  return <Image src={circle ? "/brand/circle.png" : "/brand/family.png"} width={size} height={size} alt="" aria-hidden="true" unoptimized />;
}

/** FamilyAI's logo, on every way into it. */
export function AiMark({ size = 28 }: { size?: number }) {
  return <Image src="/brand/ai.png" width={size} height={size} alt="" aria-hidden="true" unoptimized />;
}
