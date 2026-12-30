import test from "node:test";
import assert from "node:assert/strict";
import { request, ApiError } from "../src/shared/api.ts";

test("uses the same-origin API and sends JSON", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "/api/reports");
    assert.equal(init.headers.get("Content-Type"), "application/json");
    return Response.json({ received: true });
  });
  assert.deepEqual(await request("reports", {method: "POST", body: "{}"}), {received:true});
});

test("retains API failure status and message", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json({detail:"Conflict"}, {status:409}));
  await assert.rejects(request("incidents"), e => e instanceof ApiError && e.status === 409 && e.message === "Conflict");
});
