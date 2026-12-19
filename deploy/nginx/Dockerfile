# syntax=docker/dockerfile:1
FROM node:22.12-bookworm-slim AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
COPY frontend/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27.3-alpine
COPY deploy/nginx/nginx.conf /etc/nginx/nginx.conf
COPY deploy/nginx/templates/ /etc/nginx/templates/
COPY deploy/nginx/security-headers.conf /etc/nginx/kc-security-headers.conf
COPY --chmod=0755 deploy/nginx/05-kc-tmpconf.sh /docker-entrypoint.d/05-kc-tmpconf.sh
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 8080 8081
