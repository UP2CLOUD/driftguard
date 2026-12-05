import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

for (const [session, authorized, scope, expected] of [
  [null, false, "999", 401],
  [{ user: {} }, false, "999", 403],
  [{ user: {} }, false, "", 403],
  [{ user: {} }, true, "999", 200],
]) {
  test(`task polling: session=${!!session}, scope=${scope}, allowed=${authorized}`, async () => {
    let forwarded = false;
    const context = { exports: {}, require: (name) => {
      if (name === "next/server") return { NextResponse: { json: (body, options) => ({ body, status: options.status }) } };
      if (name === "@/auth") return { auth: async () => session };
      if (name === "@/lib/auth-utils") return { checkInstallationAccess: async (id) => {
        assert.equal(id, scope); return { authorized };
      } };
      if (name === "@/lib/backend") return { beProxy: async (path) => {
        forwarded = true;
        assert.equal(path, "/api/v1/scans/tasks/999%3Atask%3Asignature?installation_id=999");
        return { body: { state: "pending" }, status: 200 };
      } };
      throw new Error(name);
    } };
    vm.runInNewContext(ts.transpileModule(readFileSync(new URL("../app/api/scan/tasks/[taskId]/route.ts", import.meta.url), "utf8"), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText, context);
    const response = await context.exports.GET({ nextUrl: new URL(`http://localhost/?installation_id=${scope}`) }, {
      params: Promise.resolve({ taskId: "999:task:signature" }),
    });
    assert.equal(response.status, expected);
    assert.equal(forwarded, expected === 200);
  });
}
