# bondengine dashboard (Next.js standalone server).
#
# The API address is compiled into the route rewrites at build time:
#   docker build --build-arg BONDENGINE_API_URL=http://api:8000 -t bondengine-web web
#
# Lint, typecheck (inside `next build`) and unit tests run during the build, so
# an image only exists if they pass.

FROM node:24.23.0-alpine3.25 AS deps
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
# Generous retries: slow links otherwise fail on large registry responses.
RUN npm ci --no-audit --no-fund --fetch-retries=5 --fetch-retry-maxtimeout=120000 --fetch-timeout=600000

FROM deps AS build
ARG BONDENGINE_API_URL=http://api:8000
ENV BONDENGINE_API_URL=${BONDENGINE_API_URL} \
    NEXT_TELEMETRY_DISABLED=1
COPY . .
RUN npm run lint && npm test && npm run build

FROM node:24.23.0-alpine3.25 AS runner
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /app
# standalone output = server.js + only the node_modules it actually needs
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.js"]
