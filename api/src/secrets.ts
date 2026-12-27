import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import type { Sql } from "./db.js";

const PREFIX = "enc:v1:";
const AAD = Buffer.from("home-guard:camera-source"); // ties ciphertexts to their purpose

export const isSealed = (value: string) => value.startsWith(PREFIX);

/**
 * AES-256-GCM for secrets at rest (camera RTSP URLs hold passwords). The key comes from SECRETS_KEY and never
 * touches the database. Format: "enc:v1:" + base64(iv[12] | ciphertext | tag[16]); the detector reads the same.
 */
export class SecretBox {
  private readonly key: Buffer;

  constructor(base64Key: string) {
    this.key = Buffer.from(base64Key, "base64");
    if (this.key.length !== 32) throw new Error("SECRETS_KEY must be 32 random bytes, base64-encoded (openssl rand -base64 32)");
  }

  seal(plain: string): string {
    const iv = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", this.key, iv).setAAD(AAD);
    const body = Buffer.concat([cipher.update(plain, "utf8"), cipher.final()]);
    return PREFIX + Buffer.concat([iv, body, cipher.getAuthTag()]).toString("base64");
  }

  /** Decrypts a sealed value; anything else is returned as is (rows written before encryption). */
  open(value: string): string {
    if (!isSealed(value)) return value;
    const raw = Buffer.from(value.slice(PREFIX.length), "base64");
    const decipher = createDecipheriv("aes-256-gcm", this.key, raw.subarray(0, 12)).setAAD(AAD);
    decipher.setAuthTag(raw.subarray(-16));
    return Buffer.concat([decipher.update(raw.subarray(12, -16)), decipher.final()]).toString("utf8");
  }
}

/** One-way data migration: encrypt camera sources still stored in plain text. Safe to run repeatedly. */
export async function sealPlaintextSources(sql: Sql, box: SecretBox): Promise<number> {
  const rows = await sql<{ id: string; source: string }[]>`select id, source from cameras where source not like 'enc:v1:%'`;
  for (const row of rows) await sql`update cameras set source = ${box.seal(row.source)} where id = ${row.id} and source = ${row.source}`;
  return rows.length;
}
