import type { FastifyInstance } from "fastify";
import { z } from "zod";
import type { Deps } from "../app.js";
import { Auth, COOKIE, check } from "../auth.js";

const Login = z.object({ email: z.string().email(), password: z.string().min(1) });

export default async function authRoutes(app: FastifyInstance, { sql, auth, config }: Deps) {
  app.post("/api/auth/login", { config: { rateLimit: { max: 10, timeWindow: "1 minute" } } }, async (req, reply) => {
    const { email, password } = Login.parse(req.body);
    const [user] = await sql<{ id: string; email: string; password_hash: string }[]>`
      select id, email, password_hash from users where email = ${email.toLowerCase()}`;
    if (!user || !(await check(password, user.password_hash))) return reply.code(401).send({ error: "wrong email or password" });
    reply.setCookie(COOKIE, await auth.sign(user.id, user.email), {
      httpOnly: true,
      sameSite: "lax",
      secure: config.COOKIE_SECURE,
      path: "/",
      maxAge: Auth.ttl,
    });
    return { id: user.id, email: user.email };
  });

  app.post("/api/auth/logout", async (_req, reply) => reply.clearCookie(COOKIE, { path: "/" }).send({ ok: true }));
  app.get("/api/auth/me", async (req) => req.user);
}
