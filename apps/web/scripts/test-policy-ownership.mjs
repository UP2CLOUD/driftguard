import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

for (const method of ["POST", "PATCH", "DELETE"]) {
  for (const [authorized, policies, expected] of [
    [false, [{ id: "owned" }], 403],
    [true, [{ id: "foreign" }], method === "POST" ? 200 : 403],
    [true, null, method === "POST" ? 200 : 403],
    [true, [{ id: "owned" }], 200],
  ]) {
    test(`${method}: member=${authorized}, policies=${JSON.stringify(policies)}`, async () => {
      let forwarded = false;
      const context = {
        exports: {}, URL,
        require: (module) => {
          if (module === "next/server") return { NextResponse: { json: (body, options) => ({ status: options.status }) } };
          if (module === "@/auth") return { auth: async () => ({ user: {} }) };
          if (module === "@/lib/auth-utils") return { checkInstallationAccess: async (id) => {
            assert.equal(id, "999"); return { authorized };
          } };
          if (module === "@/lib/backend") return {
            beGet: async (path) => { assert.equal(path, "/api/v1/policies?installation_id=999"); return policies; },
            beProxy: async () => { forwarded = true; return { body: {}, status: 200 }; },
          };
          throw new Error(module);
        },
      };
      const file = method === "POST" ? "../app/api/policies/route.ts" : "../app/api/policies/[id]/route.ts";
      vm.runInNewContext(ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
        compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
      }).outputText, context);
      const response = await context.exports[method]({
        url: "http://localhost/api/policies/owned?installation_id=999",
        json: async () => ({ installation_id: 999, name: "test" }),
      }, { params: Promise.resolve({ id: "owned" }) });
      assert.equal(response.status, expected);
      assert.equal(forwarded, expected === 200);
    });
  }
}
