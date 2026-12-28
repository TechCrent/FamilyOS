import { NextResponse, type NextRequest } from "next/server";

/** What a console page may load and run: only our own files, and scripts carrying this page's one-time value. Anything
 *  slipped into a page doesn't have it, so the browser won't run it. */
export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  // Reloading while developing needs both extras below. The address the browser asked for: nextUrl can say localhost on a real server.
  const developing = /^localhost(:|$)/.test(request.headers.get("host") || "");
  const policy = [
    "default-src 'none'",
    // wasm: the vault's library.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic' 'wasm-unsafe-eval'${developing ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "font-src 'self'",
    `connect-src 'self' blob: data:${developing ? " ws: wss:" : ""}`,
    "worker-src 'self' blob:",
    "frame-src 'self' blob:",
    "manifest-src 'self'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");

  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy); // Next.js reads the value here and adds it to its own scripts
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  response.headers.set("X-Frame-Options", "DENY");
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("Referrer-Policy", "no-referrer");
  return response;
}

export const config = {
  matcher: [{ source: "/((?!api/|_next/static|_next/image|favicon.ico).*)", missing: [{ type: "header", key: "next-router-prefetch" }] }],
};
