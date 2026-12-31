# Pesaa Shop: production image (same shape as Super Admin's). NEXT_PUBLIC_* values are fixed at BUILD time, so they come in as
# build args; SHOP_DOMAINS and API_URL are also passed at run time (docker-compose.prod.yml).
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ARG SHOP_DOMAINS
ENV SHOP_DOMAINS=$SHOP_DOMAINS
RUN npm run build && npm prune --omit=dev

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --chown=node:node --from=build /app ./
USER node
EXPOSE 3000
CMD ["node_modules/.bin/next", "start", "-p", "3000", "-H", "0.0.0.0"]
