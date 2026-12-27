# Build context: repository root (needs db/migrations).
FROM node:22-alpine AS build
WORKDIR /app
COPY api/package.json api/package-lock.json ./
RUN npm ci
COPY api/tsconfig.json api/tsconfig.build.json ./
COPY api/src ./src
RUN npm run build && npm prune --omit=dev

FROM node:22-alpine
ENV NODE_ENV=production MIGRATIONS_DIR=/app/migrations MEDIA_DIR=/data/media
WORKDIR /app
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist
COPY api/package.json ./
COPY db/migrations ./migrations
USER node
EXPOSE 4000
# 127.0.0.1, not localhost: where localhost resolves to ::1 first (Docker Desktop) the IPv4-only listener refuses it.
HEALTHCHECK --interval=10s --start-period=30s CMD wget -qO- http://127.0.0.1:4000/readyz || exit 1
CMD ["node", "dist/index.js"]
