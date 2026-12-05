import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

function loadClient(file, env, browser = false) {
  const calls = [];
  const context = {
    exports: {},
    process: { env },
    AbortSignal,
    console,
    ...(browser ? { window: {} } : {}),
    fetch: async (url, options) => {
      calls.push({ url, options });
      return { ok: true, json: async () => ({ id: "org" }) };
    },
  };
  const source = readFileSync(new URL(`../lib/${file}.ts`, import.meta.url), "utf8");
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  vm.runInNewContext(outputText, context);
  return { client: context.exports, calls };
}

for (const file of ["api", "backend"]) {
  for (const internal of [undefined, "http://api:8000"]) {
    test(`${file}: server uses ${internal ? "runtime internal URL" : "public fallback"}`, async () => {
      const { client, calls } = loadClient(file, {
        BACKEND_API_URL: internal,
        NEXT_PUBLIC_API_URL: "https://public.example",
        SECRET_KEY: "test-only-secret",
      });
      if (file === "api") await client.getOrg("999");
      else await client.beGet("/api/v1/orgs/by-installation/999");
      assert.equal(calls[0].url, `${internal || "https://public.example"}/api/v1/orgs/by-installation/999`);
      assert.equal(calls[0].options.headers.Authorization, "Bearer test-only-secret");
    });
  }
}

test("browser client never uses internal URL or server credentials", async () => {
  const { client, calls } = loadClient("api", {
    BACKEND_API_URL: "http://api:8000",
    NEXT_PUBLIC_API_URL: "https://public.example",
    SECRET_KEY: "test-only-secret",
  }, true);
  await client.getOrg("999");
  assert.equal(calls[0].url, "https://public.example/api/v1/orgs/by-installation/999");
  assert.equal(calls[0].options.headers.Authorization, undefined);
});
