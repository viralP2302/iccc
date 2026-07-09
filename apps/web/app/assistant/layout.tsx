import { notFound } from "next/navigation";
import type { ReactNode } from "react";

// AI Assistant (OpenClaw) is deferred to V2. Until NEXT_PUBLIC_ASSISTANT_ENABLED
// is set to "true", the /assistant route returns 404 so nobody can reach a
// half-configured assistant by typing the URL directly.
export default function AssistantLayout({ children }: { children: ReactNode }) {
  if (process.env.NEXT_PUBLIC_ASSISTANT_ENABLED !== "true") {
    notFound();
  }
  return children;
}
