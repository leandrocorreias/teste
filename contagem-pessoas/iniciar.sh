#!/usr/bin/env sh
# Inicia o app e mostra o link HTTPS para abrir no celular.
set -e
cd "$(dirname "$0")"
echo "Construindo e iniciando (a primeira vez demora alguns minutos)..."
docker compose -f docker-compose.local.yml up -d --build
echo "Aguardando o link do túnel..."
for i in $(seq 1 60); do
  URL=$(docker compose -f docker-compose.local.yml logs tunnel 2>/dev/null | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1)
  [ -n "$URL" ] && break
  sleep 2
done
if [ -z "$URL" ]; then
  echo "Não encontrei o link. Veja: docker compose -f docker-compose.local.yml logs tunnel"; exit 1
fi
echo ""
echo "======================================================"
echo "  Abra no celular:  $URL"
echo "======================================================"
echo "Para parar: docker compose -f docker-compose.local.yml down"
