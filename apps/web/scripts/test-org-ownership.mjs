import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

for (const suffix of ["aws", "notifications", "notifications/test"]) {
  for (const [id, backend, expected] of [
    ["owned", [{ id: "owned", installation_id: 999, account: { login: "user" } }], 200],
    ["foreign", [{ id: "owned", installation_id: 999, account: { login: "user" } }], 403],
    ["owned", null, 403],
    ["owned", [{ id: "owned", installation_id: 999, account: { login: "foreign-org" } }], 403],
  ]) {
    test(`${suffix}: id=${id}, backend=${JSON.stringify(backend)}`, async () => {
      let forwarded = false;
      function load(file) {
        const context = { exports: {}, AbortSignal,
          fetch: async () => ({ ok: false }),
          require: (module) => {
            if (module === "next/server") return { NextResponse: { json: (body, options) => ({ status: options.status }) } };
            if (module === "@/auth") return { auth: async () => ({ user: { login: "user", accessToken: "test" } }) };
            if (module === "@/lib/auth-utils") return load("../lib/auth-utils.ts");
            if (module === "@/lib/backend") return {
              beGet: async () => backend,
              beProxy: async () => { forwarded = true; return { body: {}, status: 200 }; },
            };
            throw new Error(module);
          },
        };
        vm.runInNewContext(ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
          compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
        }).outputText, context);
        return context.exports;
      }
      const route = load(`../app/api/orgs/[id]/${suffix}/route.ts`);
      const response = await route[suffix.endsWith("test") ? "POST" : "PATCH"]({
        json: async () => ({}),
      }, { params: Promise.resolve({ id }) });
      assert.equal(response.status, expected);
      assert.equal(forwarded, expected === 200);
    });
  }
}
