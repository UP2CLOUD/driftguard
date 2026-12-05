import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/auth";
import { checkInstallationAccess } from "@/lib/auth-utils";
import { beProxy } from "@/lib/backend";

export async function GET(
  req: NextRequest,
  { params }: { params: Promise<{ taskId: string }> },
) {
  const session = await auth();
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const installationId = req.nextUrl.searchParams.get("installation_id") ?? "";
  const { authorized } = await checkInstallationAccess(installationId);
  if (!authorized) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  const { taskId } = await params;

  const { body, status } = await beProxy(`/api/v1/scans/tasks/${encodeURIComponent(taskId)}?installation_id=${encodeURIComponent(installationId)}`, { method: "GET", timeout: 5000 });
  if (body === null) return new NextResponse(null, { status });
  return NextResponse.json(body, { status });
}
