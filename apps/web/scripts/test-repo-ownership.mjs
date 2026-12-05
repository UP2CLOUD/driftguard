import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

for (const suffix of ["", "/enable", "/disable"]) {
  for (const [authorized, repos, expected] of [
    [false, [{ id: "owned" }], 403],
    [true, [{ id: "foreign" }], 403],
    [true, null, 403],
    [true, [{ id: "owned" }], 200],
  ]) {
    test(`repo${suffix}: authorized=${authorized}, repos=${JSON.stringify(repos)}`, async () => {
      let forwarded = false;
      function load(path) {
        const context = { exports: {}, URL, require: (module) => {
          if (module === "next/server") return { NextResponse: { json: (body, options) => ({ status: options.status }) } };
          if (module === "@/auth") return { auth: async () => ({ user: {} }) };
          if (module === "@/lib/auth-utils") return { checkInstallationAccess: async () => ({ authorized }) };
          if (module === "@/lib/repo-access") return load("../lib/repo-access.ts");
          if (module === "@/lib/backend") return {
            beGet: async (url) => { assert.equal(url, "/api/v1/repos?installation_id=999"); return repos; },
            beProxy: async () => { forwarded = true; return { body: {}, status: 200 }; },
          };
          throw new Error(module);
        } };
        vm.runInNewContext(ts.transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
          compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
        }).outputText, context);
        return context.exports;
      }
      const route = load(`../app/api/repos/[repoId]${suffix}/route.ts`);
      const response = await route[suffix ? "POST" : "PATCH"]({
        url: "http://localhost/api/repos/owned?installation_id=999",
        json: async () => ({ enabled: true }),
      }, { params: Promise.resolve({ repoId: "owned" }) });
      assert.equal(response.status, expected);
      assert.equal(forwarded, expected === 200);
    });
  }
}
