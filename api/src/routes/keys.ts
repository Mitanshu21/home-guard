import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { z } from "zod";
import type { Deps } from "../app.js";
import { keyHash, newKey } from "../auth.js";

/** Keys are managed from a signed-in session only, so a leaked key cannot mint more keys. */
const sessionOnly = async (req: FastifyRequest, reply: FastifyReply) => {
  if (req.user?.via !== "session") return reply.code(403).send({ error: "API keys are managed from the dashboard" });
};

export default async function keyRoutes(app: FastifyInstance, { sql }: Deps) {
  app.get(
    "/api/keys",
    { preHandler: sessionOnly },
    async () => sql`select id, name, prefix, created_at, last_used_at from api_keys order by created_at`,
  );

  app.post("/api/keys", { preHandler: sessionOnly }, async (req, reply) => {
    const { name } = z.object({ name: z.string().trim().min(1).max(80) }).parse(req.body);
    const key = newKey();
    const [row] = await sql`
      insert into api_keys (user_id, name, prefix, hash)
      values (${req.user?.id ?? ""}, ${name}, ${key.slice(0, 7)}, ${keyHash(key)})
      returning id, name, prefix, created_at`;
    return reply.code(201).send({ ...row, key }); // the only time the key is shown
  });

  app.delete("/api/keys/:id", { preHandler: sessionOnly }, async (req, reply) => {
    const { id } = z.object({ id: z.string().uuid() }).parse(req.params);
    const [row] = await sql`delete from api_keys where id = ${id} returning id`;
    return row ? reply.code(204).send() : reply.code(404).send({ error: "not found" });
  });
}
