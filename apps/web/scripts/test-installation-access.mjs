import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

const source = readFileSync(new URL("../lib/auth-utils.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});

for (const [name, id, data, expected] of [
  ["backend unavailable", "999", null, false],
  ["no installations", "999", [], false],
  ["different installation", "999", [{ installation_id: 123 }], false],
  ["verified installation", "999", [{ installation_id: 999, account: { login: "user" } }], true],
  ["partial numeric ID", "999garbage", [{ installation_id: 999 }], false],
  ["dummy ID", "dummy", [{ installation_id: 999 }], false],
  ["unverified organization", "999", [{ installation_id: 999, account: { login: "other-org" } }], false],
  ["legacy record", "999", [{ installation_id: 999 }], false],
  ["empty ID", "", [{ installation_id: 999 }], false],
]) {
  test(`installation access: ${name}`, async () => {
    const context = {
      exports: {},
      AbortSignal,
      fetch: async () => ({ ok: false }),
      require: (module) => {
        if (module === "@/auth") return { auth: async () => ({ user: { accessToken: "test", login: "user" } }) };
        if (module === "@/lib/backend") return { beGet: async () => data };
        throw new Error(`Unexpected import: ${module}`);
      },
    };
    vm.runInNewContext(outputText, context);
    assert.equal((await context.exports.checkInstallationAccess(id)).authorized, expected);
  });
}

for (const state of ["active", "pending", "error"]) {
  test(`organization membership: ${state}`, async () => {
    const context = {
      exports: {}, AbortSignal,
      fetch: async () => {
        if (state === "error") throw new Error("unavailable");
        return { ok: true, json: async () => ({ state }) };
      },
      require: (module) => module === "@/auth"
        ? { auth: async () => ({ user: { accessToken: "test", login: "user" } }) }
        : { beGet: async () => [{ installation_id: 999, account: { login: "org" } }] },
    };
    vm.runInNewContext(outputText, context);
    assert.equal((await context.exports.checkInstallationAccess("999")).authorized, state === "active");
  });
}

for (const route of ["upload", "trigger"]) {
  for (const allowed of [false, true]) {
    test(`${route}: ${allowed ? "allows member" : "blocks cross-tenant request"}`, async () => {
      let forwarded = false;
      const context = {
        exports: {},
        require: (module) => {
          if (module === "next/server") return { NextResponse: { json: (body, options) => ({ body, status: options.status }) } };
          if (module === "@/auth") return { auth: async () => ({ user: {} }) };
          if (module === "@/lib/auth-utils") return { checkInstallationAccess: async (id) => {
            assert.equal(id, "999"); return { authorized: allowed };
          } };
          if (module === "@/lib/backend") return { beProxy: async () => { forwarded = true; return { body: {}, status: 200 }; } };
          throw new Error(module);
        },
      };
      const routeSource = readFileSync(new URL(`../app/api/scan/${route}/route.ts`, import.meta.url), "utf8");
      vm.runInNewContext(ts.transpileModule(routeSource, {
        compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
      }).outputText, context);
      const result = await context.exports.POST({
        json: async () => ({ installation_id: 999 }),
        formData: async () => new Map([["installation_id", "999"]]),
      });
      assert.equal(result.status, allowed ? 200 : 403);
      assert.equal(forwarded, allowed);
    });
  }
}

test("installation listing excludes foreign, pending and legacy organizations", async () => {
  const data = [
    { installation_id: 1, account: { login: "user" } },
    { installation_id: 2, account: { login: "member-org" } },
    { installation_id: 3, account: { login: "foreign-org" } },
    { installation_id: 4, account: { login: "pending-org" } },
    { installation_id: 5 },
  ];
  const context = {
    exports: {}, AbortSignal,
    fetch: async (url) => ({
      ok: !url.endsWith("foreign-org"),
      json: async () => ({ state: url.endsWith("member-org") ? "active" : "pending" }),
    }),
    require: (module) => {
      if (module === "@/auth") return {};
      if (module === "@/lib/backend") return { beGet: async () => data };
      throw new Error(module);
    },
  };
  vm.runInNewContext(outputText, context);
  const listing = { exports: {}, require: () => context.exports };
  const listingSource = readFileSync(new URL("../lib/installations.ts", import.meta.url), "utf8");
  vm.runInNewContext(ts.transpileModule(listingSource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText, listing);
  const result = await listing.exports.getInstallations({ user: { accessToken: "test", login: "user" } });
  assert.deepEqual(Array.from(result, (item) => item.id), [1, 2]);
  assert.equal((await listing.exports.getInstallations(null)).length, 0);
});
