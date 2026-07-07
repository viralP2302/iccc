export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

// AI Assistant (OpenClaw) is deferred to V2. Kept behind a flag (default off) so
// the nav link, floating widget, and /assistant page stay hidden until OpenClaw
// is provisioned. Flip NEXT_PUBLIC_ASSISTANT_ENABLED=true to re-enable.
export const ASSISTANT_ENABLED = process.env.NEXT_PUBLIC_ASSISTANT_ENABLED === "true";

export const DEFAULT_OPERATOR_EMAIL = process.env.NEXT_PUBLIC_OPERATOR_EMAIL || "";

function nameFromEmail(email: string) {
  const localPart = email.split("@", 1)[0] || email;
  return localPart
    .split(/[._-]+/)
    .filter(Boolean)
    .map((part) => `${part.charAt(0).toUpperCase()}${part.slice(1)}`)
    .join(" ");
}

export const DEFAULT_OPERATOR_NAME =
  process.env.NEXT_PUBLIC_OPERATOR_NAME || (DEFAULT_OPERATOR_EMAIL ? nameFromEmail(DEFAULT_OPERATOR_EMAIL) : "");

export const DEFAULT_MANAGER_UPN = process.env.NEXT_PUBLIC_MANAGER_UPN || "";

// Temporary until Entra SSO/domain discovery is enforced.
export const DEFAULT_UPN_DOMAIN = process.env.NEXT_PUBLIC_UPN_DOMAIN || "example.com";
