import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/auth";
import { beProxy } from "@/lib/backend";
import { checkInstallationAccess } from "@/lib/auth-utils";

export async function POST(req: NextRequest) {
  const session = await auth();
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  let body: unknown;
  try { body = await req.json(); } catch { return NextResponse.json({ error: "Invalid request body" }, { status: 400 }); }

  const installationId = body && typeof body === "object" && "installation_id" in body
    ? String(body.installation_id) : "";
  if (!/^\d+$/.test(installationId)) {
    return NextResponse.json({ error: "Invalid installation_id" }, { status: 400 });
  }
  const { authorized } = await checkInstallationAccess(installationId);
  if (!authorized) return NextResponse.json({ error: "Forbidden" }, { status: 403 });

  const { body: data, status } = await beProxy(`/api/v1/scans/trigger`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    timeout: 30000,
  });
  if (data === null) return new NextResponse(null, { status });
  return NextResponse.json(data, { status });
}
