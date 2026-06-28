export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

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
