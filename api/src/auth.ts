import bcrypt from "bcryptjs";
import type { FastifyReply, FastifyRequest } from "fastify";
import { jwtVerify, SignJWT } from "jose";
import type { Sql } from "./db.js";

export const COOKIE = "hg_session";
const TTL_S = 7 * 24 * 3600;

export class Auth {
  private key: Uint8Array;

  constructor(secret: string) {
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

  /** onRequest hook: everything under /api needs a session except login. */
  guard = async (req: FastifyRequest, reply: FastifyReply) => {
    if (!req.url.startsWith("/api/") || req.url.startsWith("/api/auth/login")) return;
    const user = await this.verify(req.cookies[COOKIE]);
    if (!user) return reply.code(401).send({ error: "unauthorized" });
    req.user = user;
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
    user?: { id: string; email: string };
  }
}
