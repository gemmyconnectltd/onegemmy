#!/bin/bash
# Deploy Pesaa Shop (ecommerce/) to production, everything in one go:
#   cd ~/apps/onegemmy && git pull && bash scripts/deploy-shop.sh
# 1. Wildcard certificate for shop.pesaa.io and *.shop.pesaa.io (first run only; certbot asks you to add a DNS TXT record).
# 2. Nginx site from deploy/shop/pesaa-shop.nginx.conf (first run only, or when the file in the repo changed).
# 3. Database migrations (scripts/vps-migrate.sh).
# 4. Builds and (re)starts the pesaa-shop container on 127.0.0.1:3006, then checks it answers.
# Needs DNS A records for shop.pesaa.io and *.shop.pesaa.io pointing at this server before the first run.
set -e
ROOT="$HOME/apps/onegemmy"
DOMAIN="shop.pesaa.io"
PORT=3006
CERT="/etc/letsencrypt/live/$DOMAIN/fullchain.pem"
SITE="/etc/nginx/sites-available/pesaa-shop"
cd "$ROOT"

echo "======================================"
echo "🛒 Pesaa Shop deployment (*.$DOMAIN)"
echo "======================================"

# 1. Certificate
if ! sudo test -f "$CERT"; then
    echo
    echo "🔐 No certificate for $DOMAIN yet. certbot will show a TXT record: add it at your DNS provider for"
    echo "   _acme-challenge.$DOMAIN, wait a minute, then press Enter in certbot."
    sudo certbot certonly --manual --preferred-challenges dns -d "$DOMAIN" -d "*.$DOMAIN"
fi

# 2. Nginx
if ! sudo cmp -s deploy/shop/pesaa-shop.nginx.conf "$SITE"; then
    echo
    echo "🌐 Installing the nginx site for $DOMAIN..."
    sudo cp deploy/shop/pesaa-shop.nginx.conf "$SITE"
    sudo ln -sf "$SITE" /etc/nginx/sites-enabled/pesaa-shop
    sudo nginx -t
    sudo systemctl reload nginx
fi

# 3. Database
echo
echo "🗄️  Running database migrations..."
sh scripts/vps-migrate.sh

# 4. Shop container
cd "$ROOT/ecommerce"
if ss -ltn 2>/dev/null | grep -q "127.0.0.1:$PORT " && ! docker ps --format '{{.Names}}' | grep -q '^pesaa-shop-'; then
    echo "❌ Port $PORT is already used by something else. Change it in ecommerce/docker-compose.prod.yml and the nginx file."
    exit 1
fi
echo
echo "🚀 Building and starting the shop..."
docker compose -p pesaa-shop -f docker-compose.prod.yml up -d --build

for i in $(seq 1 30); do
    code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/" || true)
    if [ "$code" != "000" ] && [ "$code" -lt 500 ]; then
        public=$(curl -s -o /dev/null -w '%{http_code}' "https://$DOMAIN/" || true)
        echo "✅ Production shop is up (local HTTP $code, https://$DOMAIN HTTP $public)"
        echo "   Switch Online shop on for a business in Super Admin; its shop is https://{slug}.$DOMAIN"
        exit 0
    fi
    sleep 2
done
echo "❌ The shop did not start. Logs:"
docker compose -p pesaa-shop -f docker-compose.prod.yml logs --tail=50
exit 1
