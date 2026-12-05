import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

for (const [authorized, org, incident, expected] of [
  [false, { id: "owned" }, { org_id: "owned" }, 403],
  [true, null, { org_id: "owned" }, 403],
  [true, { id: "owned" }, null, 403],
  [true, { id: "owned" }, { org_id: "foreign" }, 403],
  [true, { id: "owned" }, { org_id: "owned" }, 200],
]) {
  test(`incident ownership ${JSON.stringify([authorized, org, incident])}`, async () => {
    let forwarded = false;
    function load(path) {
      const context = { exports: {}, URL, require: (module) => {
        if (module === "next/server") return { NextResponse: { json: (body, options) => ({ status: options.status }) } };
        if (module === "@/auth") return { auth: async () => ({ user: {} }) };
        if (module === "@/lib/auth-utils") return { checkInstallationAccess: async () => ({ authorized }) };
        if (module === "@/lib/incident-access") return load("../lib/incident-access.ts");
        if (module === "@/lib/backend") return {
          beGet: async (url) => url.includes("by-installation") ? org : incident,
          beProxy: async () => { forwarded = true; return { body: {}, status: 200 }; },
        };
        throw new Error(module);
      } };
      vm.runInNewContext(ts.transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
        compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
      }).outputText, context);
      return context.exports;
    }
    const helper = load("../lib/incident-access.ts");
    const resource = await helper.getOwnedIncident("999", "incident");
    assert.equal(resource === null, expected === 403);
    const route = load("../app/api/incidents/[id]/route.ts");
    const result = await route.PATCH({
      url: "http://localhost/api/incidents/incident?installation_id=999",
      json: async () => ({ status: "resolved" }),
    }, { params: Promise.resolve({ id: "incident" }) });
    assert.equal(result.status, expected);
    assert.equal(forwarded, expected === 200);
  });
}
