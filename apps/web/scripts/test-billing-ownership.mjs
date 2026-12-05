import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

for (const route of ["checkout", "portal"]) {
  for (const [orgId, authorized, expected] of [["owned", true, 200], ["foreign", true, 403], ["owned", false, 403]]) {
    test(`${route}: org=${orgId}, installation access=${authorized}`, async () => {
      let billingCalled = false;
      let resolved = false;
      const billing = async (id) => {
        billingCalled = true;
        assert.equal(id, "owned");
        return "https://billing.example";
      };
      const context = {
        exports: {}, console,
        require: (module) => {
          if (module === "next/server") return { NextResponse: { json: (body, options) => ({ body, status: options?.status ?? 200 }) } };
          if (module === "@/auth") return { auth: async () => ({ user: {} }) };
          if (module === "@/lib/auth-utils") return { checkInstallationAccess: async () => ({ authorized }) };
          if (module === "@/lib/api") return {
            ApiError: class extends Error {},
            getOrg: async (id) => { resolved = true; assert.equal(id, "999"); return { id: "owned" }; },
            internalStartCheckout: billing, internalOpenPortal: billing,
          };
          throw new Error(module);
        },
      };
      const source = readFileSync(new URL(`../app/api/billing/${route}/route.ts`, import.meta.url), "utf8");
      vm.runInNewContext(ts.transpileModule(source, {
        compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
      }).outputText, context);
      const result = await context.exports.POST({ json: async () => ({ orgId, installationId: "999", plan: "pro" }) });
      assert.equal(result.status, expected);
      assert.equal(billingCalled, expected === 200);
      assert.equal(resolved, authorized);
    });
  }
}
