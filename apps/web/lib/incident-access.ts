import { checkInstallationAccess } from "@/lib/auth-utils";
import { beGet } from "@/lib/backend";

export async function getOwnedIncident<T extends { org_id: string }>(installationId: string, id: string): Promise<T | null> {
  const { authorized } = await checkInstallationAccess(installationId);
  if (!authorized) return null;
  const org = await beGet<{ id: string }>(`/api/v1/orgs/by-installation/${encodeURIComponent(installationId)}`);
  if (!org) return null;
  const incident = await beGet<T>(`/api/v1/incidents/${encodeURIComponent(id)}`);
  return incident?.org_id === org.id ? incident : null;
}
