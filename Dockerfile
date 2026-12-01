# Self-hosted Zeros (Node server). Vercel deploys do not use this file.
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ENV NITRO_PRESET=node-server
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production PORT=3000
COPY --from=build --chown=node:node /app/.output ./.output
# The server needs no root: a flaw in the app must not become a flaw in the container.
USER node
EXPOSE 3000
# Any HTTP answer (even a redirect or 401) means the server is up; only a refused connection fails.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/').then(()=>process.exit(0),()=>process.exit(1))"
CMD ["node", ".output/server/index.mjs"]
