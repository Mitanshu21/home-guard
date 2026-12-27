import { fileURLToPath } from "node:url";
import { z } from "zod";

const Env = z.object({
  DATABASE_URL: z.string().url(),
  PORT: z.coerce.number().int().default(4000),
  HOST: z.string().default("0.0.0.0"),
  JWT_SECRET: z.string().min(32, "JWT_SECRET must be at least 32 characters"),
  SECRETS_KEY: z
    .string()
    .refine((k) => Buffer.from(k, "base64").length === 32, "SECRETS_KEY must be 32 bytes, base64 (openssl rand -base64 32)"),
  ADMIN_EMAIL: z.string().email(),
  ADMIN_PASSWORD: z.string().min(10, "ADMIN_PASSWORD must be at least 10 characters"),
  MEDIA_DIR: z.string().default("/data/media"),
  MIGRATIONS_DIR: z.string().default(fileURLToPath(new URL("../../db/migrations", import.meta.url))),
  GO2RTC_URL: z.string().url().optional(),
  PUSH_BASE_URL: z.string().url().default("http://api:4000"), // how go2rtc reaches this API for phone cameras
  PUBLIC_URL: z.string().url().optional(), // links in alerts point here
  COOKIE_SECURE: z.stringbool().default(false),
  NOTIFY_MAX_ATTEMPTS: z.coerce.number().int().min(1).default(6),
  LOG_LEVEL: z.string().default("info"),
});

export type Config = z.infer<typeof Env>;

export function loadConfig(env: NodeJS.ProcessEnv = process.env): Config {
  const parsed = Env.safeParse(env);
  if (!parsed.success) throw new Error(`Invalid environment:\n${z.prettifyError(parsed.error)}`);
  return parsed.data;
}
