import type { DefaultSession } from "next-auth";
import type { JWT as DefaultJWT } from "next-auth/jwt";

type AppRole = "it_admin" | "hr_manager" | "auditor" | "requester";

declare module "next-auth" {
  interface Session {
    user: DefaultSession["user"] & {
      role: AppRole;
    };
  }

  interface User {
    role?: AppRole;
  }
}

declare module "next-auth/jwt" {
  interface JWT extends DefaultJWT {
    groups?: string[];
    role?: AppRole;
    email?: string | null;
    name?: string | null;
    picture?: string | null;
    image?: string | null;
  }
}
