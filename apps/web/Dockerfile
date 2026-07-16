# 前端镜像：pnpm 构建 → nginx 托管 + 反代 /api。构建上下文为仓库根。
FROM node:20-alpine AS build
RUN corepack enable
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web ./apps/web
COPY packages/contracts ./packages/contracts
COPY fixtures ./fixtures
RUN pnpm install --frozen-lockfile
RUN pnpm --filter @reviewagent/web build

FROM nginx:1.27-alpine
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/web/dist /usr/share/nginx/html
EXPOSE 80
