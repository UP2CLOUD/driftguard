/**
 * Installation access checking.
 *
 * IMPORTANT: GET /user/installations only works with GitHub App user-to-server
 * tokens. Our NextAuth flow uses a GitHub OAuth App token — this endpoint
 * always returns 403. We do NOT call that endpoint.
 *
 * Instead: look up installations in our own database via the backend API,
 * keyed by the GitHub username stored in the session JWT.
 */
import type { Session } from "next-auth";
import { auth } from "@/auth";
import { beGet } from "@/lib/backend";

export interface Installation {
  id: number;
  orgId?: string;
  account: {
    login: string;
    avatar_url?: string;
  };
}

export async function getAccessibleInstallations(session: Session | null): Promise<Installation[]> {
  if (!session?.user?.accessToken || !session.user.login) return [];

  const token = session.user.accessToken;
  const login = session.user.login ?? "";

  // 1. Try our backend — returns installations for this GitHub user
  const backendData = await beGet<Array<{id?: string | number; installation_id?: number; account?: {login: string; avatar_url?: string}}>>(
    `/api/v1/orgs/by-user?login=${encodeURIComponent(login)}`,
    { revalidate: 60, timeout: 3000 },
  );
  if (backendData && backendData.length > 0 && login) {
    const verified = await Promise.all(backendData.map(async (installation) => {
      const account = installation.account?.login;
      if (!account || /^installation-\d+$/.test(account)) return null;
      if (account.toLowerCase() === login.toLowerCase()) return installation;
      try {
        const response = await fetch(
          `https://api.github.com/user/memberships/orgs/${encodeURIComponent(account)}`,
          {
            headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json" },
            cache: "no-store",
            signal: AbortSignal.timeout(5000),
          },
        );
        if (!response.ok) return null;
        return (await response.json()).state === "active" ? installation : null;
      } catch {
        return null;
      }
    }));
    const accessible = verified.filter((installation) => installation !== null);
    const installations: Installation[] = accessible.map((o) => ({
      id: o.installation_id ?? (o.id as unknown as number) ?? 0,
      orgId: typeof o.id === "string" ? o.id : undefined,
      account: o.account ?? { login },
    }));
    return installations;
  }

  return [];
}

export async function checkInstallationAccess(installationId: string): Promise<{
  authorized: boolean;
  installations: Installation[];
  accessToken?: string;
}> {
  const session = await auth();
  const installations = await getAccessibleInstallations(session);
  const targetId = Number(installationId);
  const authorized = /^\d+$/.test(installationId) && Number.isSafeInteger(targetId) && targetId > 0 &&
    installations.some((installation) => installation.id === targetId);
  return { authorized, installations, accessToken: session?.user?.accessToken };
}

export async function checkOrganizationAccess(orgId: string): Promise<boolean> {
  if (!orgId) return false;
  const installations = await getAccessibleInstallations(await auth());
  return installations.some((installation) => installation.orgId === orgId);
}
