import { NextRequest, NextResponse } from "next/server";
import { BACKEND_URL } from "@/lib/backend";
import { runLocalPlaygroundScan } from "@/lib/playground-engine";

export async function POST(req: NextRequest) {
  let payload: { files?: Record<string, string>; policy_yaml?: string };
  try {
    payload = await req.json();
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload" }, { status: 400 });
  }

  const files = payload?.files ?? {};
  if (typeof files !== "object" || Object.keys(files).length === 0) {
    return NextResponse.json({ detail: "Provide at least one file in `files`" }, { status: 400 });
  }

  // Prefer Python `python-hcl2` AST backend when reachable; fall back seamlessly in <5ms
  try {
    const res = await fetch(`${BACKEND_URL}/api/v1/playground/scan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(2500),
      cache: "no-store",
    });
    if (res.ok) {
      const data = await res.json();
      return NextResponse.json({ ...data, engine: "python-hcl2-ast" });
    }
  } catch {
    // Backend cold or offline — execute deterministic edge mirror
  }

  const fallback = runLocalPlaygroundScan(files);
  return NextResponse.json(fallback);
}
