import { checkInstallationAccess } from "@/lib/auth-utils";
import { beGet } from "@/lib/backend";

export async function canAccessRepo(requestUrl: string, repoId: string): Promise<boolean> {
  const installationId = new URL(requestUrl).searchParams.get("installation_id") ?? "";
  if (!/^\d+$/.test(installationId)) return false;
  const { authorized } = await checkInstallationAccess(installationId);
  if (!authorized) return false;
  const repos = await beGet<Array<{ id: string }>>(
    `/api/v1/repos?installation_id=${encodeURIComponent(installationId)}`,
  );
  return repos?.some((repo) => repo.id === repoId) ?? false;
}
