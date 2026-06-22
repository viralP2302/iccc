import type { NextAuthOptions } from "next-auth";
import AzureADProvider from "next-auth/providers/azure-ad";

type AppRole = "it_admin" | "hr_manager" | "auditor" | "requester";

function resolveRole(groups: string[]): AppRole {
  const itAdminGroup = process.env.ENTRA_GROUP_IT_ADMIN;
  const hrGroup = process.env.ENTRA_GROUP_HR;
  const auditorGroup = process.env.ENTRA_GROUP_AUDITOR;

  if (itAdminGroup && groups.includes(itAdminGroup)) {
    return "it_admin";
  }
  if (hrGroup && groups.includes(hrGroup)) {
    return "hr_manager";
  }
  if (auditorGroup && groups.includes(auditorGroup)) {
    return "auditor";
  }
  return "requester";
}

export const authOptions: NextAuthOptions = {
  providers: [
    AzureADProvider({
      clientId: process.env.AZURE_AD_CLIENT_ID ?? "",
      clientSecret: process.env.AZURE_AD_CLIENT_SECRET ?? "",
      tenantId: process.env.AZURE_AD_TENANT_ID ?? "",
    }),
  ],
  callbacks: {
    async jwt({ token, profile }) {
      const profileGroups = Array.isArray((profile as { groups?: unknown } | undefined)?.groups)
        ? ((profile as { groups?: string[] }).groups ?? [])
        : [];
      const tokenGroups = Array.isArray(token.groups)
        ? token.groups.filter((group): group is string => typeof group === "string")
        : [];
      const groups = tokenGroups.length > 0 ? tokenGroups : profileGroups;

      token.groups = groups;
      token.role = resolveRole(groups);

      return token;
    },
    async session({ session, token }) {
      if (session.user) {
        session.user.email = token.email ?? session.user.email ?? null;
        session.user.name = token.name ?? session.user.name ?? null;
        session.user.image = (typeof token.picture === "string" ? token.picture : token.image) ?? session.user.image ?? null;
        session.user.role = token.role ?? "requester";
      }

      return session;
    },
  },
  pages: {
    signIn: "/auth/signin",
  },
  session: {
    strategy: "jwt",
  },
};
