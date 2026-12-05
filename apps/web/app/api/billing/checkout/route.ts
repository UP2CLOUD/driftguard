import { NextResponse } from "next/server";
import { checkInstallationAccess } from "@/lib/auth-utils";
import { ApiError, getOrg, internalStartCheckout } from "@/lib/api";
import { auth } from "@/auth";

export async function POST(req: Request) {
  try {
    const session = await auth();
    if (!session) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }

    const { orgId, plan, installationId } = await req.json();

    if (!orgId || !plan || !installationId) {
      return NextResponse.json({ error: "Missing required fields" }, { status: 400 });
    }

    if (typeof installationId !== "string" || typeof orgId !== "string") {
      return NextResponse.json({ error: "Invalid organization or installation" }, { status: 400 });
    }

    const { authorized } = await checkInstallationAccess(installationId);
    if (!authorized) {
      return NextResponse.json({ error: "Forbidden" }, { status: 403 });
    }

    const organization = await getOrg(installationId);
    if (organization.id !== orgId) {
      return NextResponse.json({ error: "Forbidden" }, { status: 403 });
    }

    const url = await internalStartCheckout(orgId, plan, installationId);
    return NextResponse.json({ url });
  } catch (err: unknown) {
    if (err instanceof ApiError) {
      console.error("Billing checkout API error:", err.status, err.message);
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    console.error("Error in checkout route:", err);
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Internal Server Error" },
      { status: 500 },
    );
  }
}
