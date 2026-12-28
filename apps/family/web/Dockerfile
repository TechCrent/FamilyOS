# The family app in a browser: built once into plain files, then served by Caddy. Build from the apps folder:
#   docker build -f family/web/Dockerfile .
FROM node:22-alpine AS build
WORKDIR /apps/family
COPY patches /apps/patches
COPY family/package.json family/package-lock.json ./
RUN npm ci
COPY family ./
# The country and currency offered first in forms (docs/setup/region.md).
ARG EXPO_PUBLIC_HOME_COUNTRY=""
ARG EXPO_PUBLIC_HOME_CURRENCY=""
RUN npm run web:build

FROM caddy:2-alpine
COPY family/web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /apps/family/dist /srv
EXPOSE 8080
