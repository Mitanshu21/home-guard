import { buildApp } from "./app.js";
import { seedAdmin } from "./auth.js";
import { loadConfig } from "./config.js";
import { connect, migrate } from "./db.js";
import { syncStreams } from "./go2rtc.js";
import { Notifier } from "./notifier.js";
import { SecretBox, sealPlaintextSources } from "./secrets.js";

const config = loadConfig();
const sql = connect(config.DATABASE_URL);
const app = await buildApp(sql, config, { level: config.LOG_LEVEL });

const applied = await migrate(sql, config.MIGRATIONS_DIR);
if (applied.length) app.log.info({ applied }, "migrations applied");
if (await seedAdmin(sql, config.ADMIN_EMAIL, config.ADMIN_PASSWORD)) app.log.info({ email: config.ADMIN_EMAIL }, "admin user created");

const box = new SecretBox(config.SECRETS_KEY);
const sealed = await sealPlaintextSources(sql, box);
if (sealed) app.log.info({ cameras: sealed }, "encrypted camera sources stored in plain text");

const notifier = new Notifier(sql, config, app.log);
await notifier.start();
await syncStreams(sql, box, config.GO2RTC_URL, app.log, config.PUSH_BASE_URL);
// Every minute: encrypt rows inserted outside the API (seed scripts) and re-register streams (go2rtc restarts forget them).
const resync = setInterval(async () => {
  try {
    await sealPlaintextSources(sql, box);
    await syncStreams(sql, box, config.GO2RTC_URL, app.log, config.PUSH_BASE_URL);
  } catch (err) {
    app.log.error({ err }, "periodic camera sync failed");
  }
}, 60_000);

await app.listen({ port: config.PORT, host: config.HOST });

for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.once(signal, async () => {
    app.log.info({ signal }, "shutting down");
    clearInterval(resync);
    notifier.stop();
    await app.close();
    await sql.end({ timeout: 5 });
    process.exit(0);
  });
}
