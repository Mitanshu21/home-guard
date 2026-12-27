import { Counter, collectDefaultMetrics, Histogram, Registry } from "prom-client";

export const registry = new Registry();
collectDefaultMetrics({ register: registry, prefix: "homeguard_api_" });

export const httpDuration = new Histogram({
  name: "homeguard_api_http_request_duration_seconds",
  help: "HTTP request duration",
  labelNames: ["method", "route", "status"],
  registers: [registry],
});

export const notifications = new Counter({
  name: "homeguard_notifications_total",
  help: "Alert deliveries by channel kind and result",
  labelNames: ["channel", "result"],
  registers: [registry],
});
