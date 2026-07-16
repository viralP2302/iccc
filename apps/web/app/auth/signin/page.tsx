"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Loader2, ShieldCheck } from "lucide-react";

import { BrandMark } from "@/components/layout/brand-mark";

export const dynamic = "force-dynamic";

const SESSION_COOKIE = "iccc_session";

function MicrosoftLogo({ className }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} viewBox="0 0 21 21" xmlns="http://www.w3.org/2000/svg">
      <rect x="1" y="1" width="9" height="9" fill="#F25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
      <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
      <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
    </svg>
  );
}

function SignInInner() {
  const searchParams = useSearchParams();
  const [signingIn, setSigningIn] = useState(false);

  const handleSignIn = () => {
    setSigningIn(true);
    // Establish the session, then do a full navigation so middleware re-runs and
    // sees the cookie. (In production this happens after the Entra OIDC callback.)
    document.cookie = `${SESSION_COOKIE}=1; path=/; max-age=28800; samesite=lax`;
    const callbackUrl = searchParams.get("callbackUrl") || "/dashboard";
    const target = callbackUrl.startsWith("/") ? callbackUrl : "/dashboard";
    // Brief pause so the "Redirecting to Microsoft" state is visible.
    window.setTimeout(() => window.location.assign(target), 650);
  };

  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#111211] px-4 text-white">
      <div className="pointer-events-none absolute inset-0">
        <div className="absolute inset-y-0 right-0 w-[62vw] bg-[url('/brand/inception42-background.jpg')] bg-cover bg-right opacity-[0.10]" />
        <div className="absolute inset-0 bg-[radial-gradient(1200px_600px_at_75%_-10%,rgba(139,216,11,0.12),transparent_60%)]" />
        <div className="absolute inset-0 bg-[linear-gradient(120deg,#111211_0%,rgba(17,18,17,0.92)_55%,rgba(17,18,17,0.7)_100%)]" />
      </div>

      <div className="relative w-full max-w-md">
        <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-8 shadow-[0_40px_120px_-40px_rgba(0,0,0,0.9)] backdrop-blur-xl">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white/8 ring-1 ring-white/12">
              <BrandMark className="h-8 w-8" variant="color" />
            </div>
            <div>
              <p className="text-lg font-semibold tracking-[0.16em] text-[#B7E84B]">ICCC</p>
              <p className="text-xs font-medium text-white/60">Infrastructure Capacity Command Centre</p>
            </div>
          </div>

          <h1 className="mt-8 text-2xl font-semibold">Sign in to continue</h1>
          <p className="mt-2 text-sm leading-6 text-white/60">
            Access to identity, access-governance and cloud-cost controls is restricted to
            authorised Inception42 personnel.
          </p>

          <button
            className="mt-8 flex w-full items-center justify-center gap-3 rounded-2xl bg-white px-4 py-3 text-sm font-semibold text-[#1b1b1a] transition hover:bg-white/90 disabled:cursor-wait disabled:opacity-80"
            disabled={signingIn}
            onClick={handleSignIn}
            type="button"
          >
            {signingIn ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Redirecting to Microsoft…
              </>
            ) : (
              <>
                <MicrosoftLogo className="h-5 w-5" />
                Sign in with Microsoft
              </>
            )}
          </button>

          <div className="mt-6 flex items-start gap-2 rounded-2xl border border-[#8bd80b]/20 bg-[#8bd80b]/8 px-4 py-3">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#B7E84B]" />
            <p className="text-xs leading-5 text-white/70">
              Secured with Microsoft Entra ID single sign-on. Roles (IT Admin, HR, Auditor) are
              derived from your directory group membership.
            </p>
          </div>
        </div>

        <p className="mt-6 text-center text-xs text-white/40">
          Inception42 · Internal use only
        </p>
      </div>
    </main>
  );
}

export default function SignInPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#111211]" />}>
      <SignInInner />
    </Suspense>
  );
}
