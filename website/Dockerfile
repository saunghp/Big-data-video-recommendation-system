# The production website. compose.prod.yml builds and starts it.
FROM node:22-slim AS build
WORKDIR /app
ENV DOCKER_BUILD=1 NEXT_TELEMETRY_DISABLED=1 API_URL=http://api:8000
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000 API_URL=http://api:8000 \
    NODE_OPTIONS="--network-family-autoselection-attempt-timeout=3000 --max-old-space-size=320"
COPY --from=build --chown=node /app/.next/standalone ./
COPY --from=build --chown=node /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
CMD ["node", "server.js"]
