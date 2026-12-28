import type { Metadata } from "next";
import { headers } from "next/headers";

/**
 * What a chat app or search engine sees for a page: fixed words and our logo, never a name, a code or anything private.
 * The whole console stays out of search engines and never passes its address to another site (secret links open
 * here). The picture is served by the API at the same address (see backend/apps/platform/notifications/brand.py).
 */
const IMAGE = "/api/v1/notifications/brand/og-family.png";
const SITE_NAME = "FamilyOS";

export async function previewMetadata(title: string, description: string): Promise<Metadata> {
  const h = await headers();
  const host = h.get("x-forwarded-host") || h.get("host") || "localhost:3000";
  const proto = h.get("x-forwarded-proto") || (host.startsWith("localhost") ? "http" : "https");
  const image = { url: IMAGE, width: 1200, height: 630, alt: `${SITE_NAME} logo` };
  return {
    metadataBase: new URL(`${proto}://${host}`),
    title,
    description,
    robots: { index: false, follow: false, noarchive: true },
    referrer: "same-origin", // not "no-referrer": that would also drop the Origin header Django checks on form posts
    openGraph: { type: "website", siteName: SITE_NAME, title, description, images: [image] },
    twitter: { card: "summary_large_image", title, description, images: [IMAGE] },
  };
}
