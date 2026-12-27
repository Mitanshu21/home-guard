import { describe, expect, it } from "vitest";
import { loadConfig } from "../src/config.js";
import { isSealed, SecretBox } from "../src/secrets.js";
import { TEST_SECRETS_KEY } from "./setup.js";

const box = new SecretBox(TEST_SECRETS_KEY);
const url = "rtsp://tapo:s3cret@10.0.0.5:554/stream2";
// Made with TEST_SECRETS_KEY; detector/tests/test_secrets.py decrypts the same value.
const VECTOR = "enc:v1:tfGAazxAWMvGVv6pMVN7anpobyisLTnsHMgjSI4PMKxHl3+pR6j7RtiB6zgT3bs3otOLHLdy171lfOCXD8jtEBuWAw==";

describe("SecretBox", () => {
  it("round-trips with a fresh IV every time", () => {
    const a = box.seal(url);
    const b = box.seal(url);
    expect(isSealed(a) && a !== b && !a.includes("s3cret")).toBe(true);
    expect(box.open(a)).toBe(url);
  });

  it("passes plain-text values through (rows from before encryption)", () => {
    expect(box.open("/samples/demo-room.mp4")).toBe("/samples/demo-room.mp4");
  });

  it("rejects tampered ciphertext and a wrong key", () => {
    const sealed = box.seal(url);
    const raw = Buffer.from(sealed.slice(7), "base64");
    raw[20] = (raw[20] ?? 0) ^ 1;
    expect(() => box.open(`enc:v1:${raw.toString("base64")}`)).toThrow();
    expect(() => new SecretBox(Buffer.alloc(32, 2).toString("base64")).open(sealed)).toThrow();
  });

  it("refuses keys that are not 32 bytes", () => {
    expect(() => new SecretBox(Buffer.alloc(16).toString("base64"))).toThrow(/32/);
    const env = {
      DATABASE_URL: "postgres://x@localhost/x",
      JWT_SECRET: "x".repeat(32),
      ADMIN_EMAIL: "a@b.co",
      ADMIN_PASSWORD: "x".repeat(10),
    };
    expect(() => loadConfig({ ...env, SECRETS_KEY: "short" })).toThrow(/SECRETS_KEY/);
    expect(loadConfig({ ...env, SECRETS_KEY: TEST_SECRETS_KEY }).SECRETS_KEY).toBe(TEST_SECRETS_KEY);
  });

  it("opens the shared test vector", () => {
    expect(new SecretBox(TEST_SECRETS_KEY).open(VECTOR)).toBe(url);
  });
});
