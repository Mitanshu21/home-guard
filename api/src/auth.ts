import { createHash, randomBytes } from "node:crypto";
import bcrypt from "bcryptjs";
import type { FastifyReply, FastifyRequest } from "fastify";
import { jwtVerify, SignJWT } from "jose";
import type { Sql } from "./db.js";

export const COOKIE = "hg_session";
const TTL_S = 7 * 24 * 3600;

export const KEY_PREFIX = "hg_";
export const keyHash = (key: string) => createHash("sha256").update(key).digest("hex");
export const newKey = () => `${KEY_PREFIX}${randomBytes(24).toString("base64url")}`;

export class Auth {
  private key: Uint8Array;

  constructor(
    secret: string,
    private sql?: Sql,
  ) {
    this.key = new TextEncoder().encode(secret);
  }

  sign(userId: string, email: string): Promise<string> {
    return new SignJWT({ email })
      .setProtectedHeader({ alg: "HS256" })
      .setSubject(userId)
      .setIssuedAt()
      .setExpirationTime(`${TTL_S}s`)
      .sign(this.key);
  }

  async verify(token: string | undefined): Promise<{ id: string; email: string } | null> {
    if (!token) return null;
    try {
      const { payload } = await jwtVerify(token, this.key, { algorithms: ["HS256"] });
      return payload.sub ? { id: payload.sub, email: String(payload.email) } : null;
    } catch {
      return null;
    }
  }

  /** The user behind an API key, marking it used at most once a minute. */
  async verifyKey(key: string): Promise<{ id: string; email: string } | null> {
    if (!this.sql || !key.startsWith(KEY_PREFIX)) return null;
    const [row] = await this.sql<{ id: string; email: string; key_id: string; stale: boolean }[]>`
      select u.id, u.email, k.id as key_id, coalesce(k.last_used_at < now() - interval '1 minute', true) as stale
      from api_keys k join users u on u.id = k.user_id where k.hash = ${keyHash(key)}`;
    if (!row) return null;
    if (row.stale) await this.sql`update api_keys set last_used_at = now() where id = ${row.key_id}`;
    return { id: row.id, email: row.email };
  }

  /** onRequest hook: everything under /api needs a session cookie or an API key, except login. */
  guard = async (req: FastifyRequest, reply: FastifyReply) => {
    if (!req.url.startsWith("/api/") || req.url.startsWith("/api/auth/login")) return;
    const bearer = req.headers.authorization?.match(/^Bearer (\S+)$/)?.[1];
    const user = bearer ? await this.verifyKey(bearer) : await this.verify(req.cookies[COOKIE]);
    if (!user) return reply.code(401).send({ error: "unauthorized" });
    req.user = { ...user, via: bearer ? "key" : "session" };
  };

  static readonly ttl = TTL_S;
}

export const hash = (password: string) => bcrypt.hash(password, 12);
export const check = (password: string, digest: string) => bcrypt.compare(password, digest);

/** Create the first admin from ADMIN_EMAIL / ADMIN_PASSWORD when no user exists yet. */
export async function seedAdmin(sql: Sql, email: string, password: string): Promise<boolean> {
  const [row] = await sql<{ n: number }[]>`select count(*)::int as n from users`;
  if (row?.n) return false;
  await sql`insert into users (email, password_hash) values (${email.toLowerCase()}, ${await hash(password)})`;
  return true;
}

declare module "fastify" {
  interface FastifyRequest {
    user?: { id: string; email: string; via: "session" | "key" };
  }
}
