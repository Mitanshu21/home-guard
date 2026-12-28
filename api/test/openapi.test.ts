import { readFile } from "node:fs/promises";
import { afterAll, expect, it } from "vitest";
import type { Sql } from "../src/db.js";
import { app as build, freshDb } from "./setup.js";

let sql: Sql | undefined;
afterAll(() => sql?.end());

it("documents every /api route in docs/openapi.yaml, and nothing that does not exist", async () => {
  sql = await freshDb();
  const routes = new Set<string>();
  const app = await build(sql);
  const stack: string[] = [];
  for (const line of app.printRoutes({ commonPrefix: false }).split("\n")) {
    const m = line.match(/^(.*?)── (\S+) \(([A-Z, ]+)\)$/); // printRoutes draws a tree, four columns per level
    if (!m) continue;
    const depth = (m[1]!.length - 1) / 4;
    stack.length = depth;
    stack.push(m[2]!);
    const path = stack.join("").replace(/:(\w+)/g, "{$1}");
    if (path.startsWith("/api/")) for (const method of m[3]!.split(", ")) if (method !== "HEAD") routes.add(`${method} ${path}`);
  }
  await app.close();
  const spec = await readFile(new URL("../../docs/openapi.yaml", import.meta.url), "utf8");
  const documented = new Set<string>();
  let path = "";
  for (const line of spec.split("\n")) {
    path = line.match(/^ {2}(\/api\/\S+):$/)?.[1] ?? path;
    const method = line.match(/^ {4}(get|post|patch|put|delete):/)?.[1];
    if (method && path) documented.add(`${method.toUpperCase()} ${path}`);
  }
  expect([...documented].sort()).toEqual([...routes].sort());
});
