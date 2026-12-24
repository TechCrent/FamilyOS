# The admin console (R6): built once, served by Next.js's standalone server.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# The country and currency offered first in forms (docs/setup/region.md). Read when the console is built.
# API_PROXY_TARGET: the API's address, when the console has its own address (docs/hosting-platforms.md).
ARG API_PROXY_TARGET=""
ARG NEXT_PUBLIC_HOME_COUNTRY=""
ARG NEXT_PUBLIC_HOME_CURRENCY=""
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S app && adduser -S app -G app
COPY --from=build --chown=app:app /app/.next/standalone ./
COPY --from=build --chown=app:app /app/.next/static ./.next/static
COPY --from=build --chown=app:app /app/public ./public
USER app
EXPOSE 3000
CMD ["node", "server.js"]
