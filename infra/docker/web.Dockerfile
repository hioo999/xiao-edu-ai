FROM node:22-slim
ARG NEXT_PUBLIC_API_BASE_URL=/api
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
ENV npm_config_registry=https://registry.npmmirror.com
# 运行用户在建镜像时就建好，并让 /app 一开始就归它所有。
# 旧写法是最后 `chown -R 10001:10001 /app`：那一层会把整棵依赖树复制一遍，
# 实测 web 镜像 3.14GB 里有 1.04GB 就是它，纯属浪费。
RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --create-home app \
 && corepack enable \
 && mkdir -p /app/apps/web \
 && chown -R app:app /app
WORKDIR /app
COPY --chown=app:app package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY --chown=app:app apps/web/package.json ./apps/web/package.json
USER app
RUN pnpm install --frozen-lockfile
COPY --chown=app:app apps/web ./apps/web
RUN pnpm --dir apps/web build
CMD ["node", "apps/web/node_modules/next/dist/bin/next", "start", "apps/web"]
