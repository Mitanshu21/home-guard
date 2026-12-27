import { buildApp } from "./app.js";
import { seedAdmin } from "./auth.js";
import { loadConfig } from "./config.js";
import { connect, migrate } from "./db.js";
import { syncStreams } from "./go2rtc.js";
import { Notifier } from "./notifier.js";

const config = loadConfig();
const sql = connect(config.DATABASE_URL);
const app = await buildApp(sql, config, { level: config.LOG_LEVEL });

const applied = await migrate(sql, config.MIGRATIONS_DIR);
if (applied.length) app.log.info({ applied }, "migrations applied");
if (await seedAdmin(sql, config.ADMIN_EMAIL, config.ADMIN_PASSWORD)) app.log.info({ email: config.ADMIN_EMAIL }, "admin user created");

const notifier = new Notifier(sql, config, app.log);
await notifier.start();
await syncStreams(sql, config.GO2RTC_URL, app.log);
const resync = setInterval(() => void syncStreams(sql, config.GO2RTC_URL, app.log), 60_000); // go2rtc restarts forget streams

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
