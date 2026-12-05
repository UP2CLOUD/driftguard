import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/auth";
import { checkInstallationAccess } from "@/lib/auth-utils";
import { beGet, beProxy } from "@/lib/backend";

async function ownsPolicy(req: NextRequest, id: string): Promise<boolean> {
  const installationId = new URL(req.url).searchParams.get("installation_id") ?? "";
  const { authorized } = await checkInstallationAccess(installationId);
  if (!authorized) return false;
  const policies = await beGet<Array<{ id: string }>>(
    `/api/v1/policies?installation_id=${encodeURIComponent(installationId)}`,
  );
  return policies?.some((policy) => policy.id === id) ?? false;
}

export async function PATCH(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  const session = await auth();
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { id } = await params;
  if (!await ownsPolicy(req, id)) return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  let body: unknown;
  try { body = await req.json(); } catch { return NextResponse.json({ error: "Invalid request body" }, { status: 400 }); }

  const { body: data, status } = await beProxy(`/api/v1/policies/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (data === null) return new NextResponse(null, { status });
  return NextResponse.json(data, { status });
}

export async function DELETE(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  const session = await auth();
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { id } = await params;
  if (!await ownsPolicy(req, id)) return NextResponse.json({ error: "Forbidden" }, { status: 403 });

  const { body, status } = await beProxy(`/api/v1/policies/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (body === null) return new NextResponse(null, { status });
  return NextResponse.json(body, { status });
}
