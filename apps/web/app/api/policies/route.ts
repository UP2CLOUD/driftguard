import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/auth";
import { checkInstallationAccess } from "@/lib/auth-utils";
import { beProxy } from "@/lib/backend";

export async function POST(req: NextRequest) {
  const session = await auth();
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  let body: Record<string, unknown>;
  try {
    const raw = await req.json();
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      return NextResponse.json({ error: "Invalid request body" }, { status: 400 });
    }
    body = raw as Record<string, unknown>;
  } catch { return NextResponse.json({ error: "Invalid request body" }, { status: 400 }); }
  const { installation_id, ...policy } = body;

  const installationId = String(installation_id ?? "");
  if (!/^\d+$/.test(installationId)) return NextResponse.json({ error: "Invalid installation_id" }, { status: 400 });
  const { authorized } = await checkInstallationAccess(installationId);
  if (!authorized) return NextResponse.json({ error: "Forbidden" }, { status: 403 });

  const { body: data, status } = await beProxy(
    `/api/v1/policies?installation_id=${installationId}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(policy),
    },
  );
  if (data === null) return new NextResponse(null, { status });
  return NextResponse.json(data, { status });
}
