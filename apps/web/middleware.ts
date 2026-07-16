import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Session gate. Any request without the session cookie is bounced to the
// sign-in screen, so the app always opens on "Sign in with Microsoft" first.
//
// NOTE: This is the demo/sandbox gate. In production the same sign-in screen is
// backed by Microsoft Entra ID (Azure AD) via NextAuth (see lib/auth.ts) - the
// App Registration issues the session after a real OIDC round-trip. The route
// protection here is identical; only the credential source changes.
const SESSION_COOKIE = "iccc_session";

// The gate is OFF by default so the app is unaffected unless explicitly enabled
// (set AUTH_GATE_ENABLED=true in the environment). This keeps the login code
// dormant in the repo until we deliberately switch it on.
const AUTH_GATE_ENABLED = process.env.AUTH_GATE_ENABLED === "true";

export function middleware(request: NextRequest) {
  if (!AUTH_GATE_ENABLED || request.cookies.has(SESSION_COOKIE)) {
    return NextResponse.next();
  }

  const signInUrl = new URL("/auth/signin", request.url);
  signInUrl.searchParams.set("callbackUrl", request.nextUrl.pathname || "/");
  return NextResponse.redirect(signInUrl);
}

export const config = {
  // Protect everything except: the API proxy (guarded server-side by its own
  // secret), Next.js internals, static/brand assets, and the sign-in page.
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|brand|auth/signin).*)"],
};
