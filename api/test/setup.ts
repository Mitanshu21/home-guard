import { fileURLToPath } from "node:url";
import type { FastifyInstance } from "fastify";
import { buildApp } from "../src/app.js";
import { seedAdmin } from "../src/auth.js";
import { type Config, loadConfig } from "../src/config.js";
import { connect, migrate, type Sql } from "../src/db.js";

// Test-only key (32 bytes of 0x01). Also used by detector/tests/test_secrets.py to check both sides agree.
export const TEST_SECRETS_KEY = Buffer.alloc(32, 1).toString("base64");

export const ADMIN = { email: "admin@example.com", password: "correct horse battery" };

export function testConfig(): Config {
  return loadConfig({
    DATABASE_URL: process.env.TEST_DATABASE_URL ?? "postgres://homeguard:homeguard@localhost:5432/homeguard_test",
    JWT_SECRET: "test-secret-that-is-long-enough-for-hs256", // gitleaks:allow (test-only value)
    SECRETS_KEY: TEST_SECRETS_KEY,
    ADMIN_EMAIL: ADMIN.email,
    ADMIN_PASSWORD: ADMIN.password,
    MEDIA_DIR: fileURLToPath(new URL("./media", import.meta.url)),
    NOTIFY_MAX_ATTEMPTS: "3",
  });
}

/** Fresh schema per test file: drop everything, run the real migrations, seed the admin. */
export async function freshDb(config = testConfig()): Promise<Sql> {
  const sql = connect(config.DATABASE_URL);
  await sql.unsafe("drop schema public cascade; create schema public");
  await migrate(sql, config.MIGRATIONS_DIR);
  await seedAdmin(sql, ADMIN.email, ADMIN.password);
  return sql;
}

export async function loggedIn(app: FastifyInstance): Promise<string> {
  const res = await app.inject({ method: "POST", url: "/api/auth/login", payload: ADMIN });
  const cookie = res.cookies.find((c) => c.name === "hg_session");
  if (!cookie) throw new Error(`login failed: ${res.statusCode}`);
  return `${cookie.name}=${cookie.value}`;
}

export const app = (sql: Sql, config = testConfig()) => buildApp(sql, config, false);
