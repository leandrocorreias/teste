#!/usr/bin/env bash
# Instala/atualiza o app de Contagem de Pessoas numa VPS Ubuntu/Debian limpa.
#
#   curl -fsSL https://raw.githubusercontent.com/leandrocorreias/teste/claude/charming-ptolemy-az3f8w/contagem-pessoas/deploy/instalar-servidor.sh | sudo bash
#
# Variáveis opcionais (antes do "sudo bash" use: sudo DOMAIN=... bash):
#   DOMAIN       domínio próprio já apontado para o IP do servidor.
#                Sem domínio, usa <ip>.sslip.io (HTTPS válido, gratuito, link fixo).
#   ACCESS_CODE  código para entrar no app (gerado automaticamente se vazio).
#   BRANCH       branch do repositório (padrão: claude/charming-ptolemy-az3f8w).
set -euo pipefail

REPO="https://github.com/leandrocorreias/teste.git"
BRANCH="${BRANCH:-claude/charming-ptolemy-az3f8w}"
DIR=/opt/contagem
APP="$DIR/contagem-pessoas"

[ "$(id -u)" -eq 0 ] || { echo "Rode como root (use sudo)."; exit 1; }
# Não derruba nada que já esteja rodando: se as portas 80/443 estiverem em uso
# por outro programa (nginx, apache, outro site), para e explica.
if ss -ltnH '( sport = :80 or sport = :443 )' 2>/dev/null | grep -q . \
   && ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q caddy; then
  echo ""
  echo "As portas 80/443 já estão em uso neste servidor:"
  ss -ltnp '( sport = :80 or sport = :443 )' || true
  echo ""
  echo "Nada foi alterado. Envie esta mensagem para ajustarmos a instalação"
  echo "(o app pode ficar atrás do servidor web que já existe)."
  exit 1
fi

echo "==> Preparando o sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl git ca-certificates openssl >/dev/null

# Memória: o build e o modelo usam bastante RAM; cria swap se houver pouca.
MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$MEM_MB" -lt 7500 ] && ! swapon --show | grep -q .; then
  echo "==> RAM de ${MEM_MB} MB: criando 4 GB de swap"
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

if ! command -v docker >/dev/null; then
  echo "==> Instalando Docker"
  curl -fsSL https://get.docker.com | sh >/dev/null
fi
systemctl enable --now docker >/dev/null 2>&1 || true

echo "==> Baixando o código ($BRANCH)"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" fetch -q origin "$BRANCH" && git -C "$DIR" checkout -q -B "$BRANCH" FETCH_HEAD
else
  git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi

cd "$APP"
# Valores passados na linha de comando têm prioridade; depois os da instalação anterior.
ARG_DOMAIN="${DOMAIN:-}"; ARG_CODE="${ACCESS_CODE:-}"
[ -f .env ] && set -a && . ./.env && set +a
DOMAIN="${ARG_DOMAIN:-${DOMAIN:-}}"; ACCESS_CODE="${ARG_CODE:-${ACCESS_CODE:-}}"
IP=$(curl -4 -fsS https://api.ipify.org || curl -4 -fsS https://ifconfig.me)
DOMAIN="${DOMAIN:-${IP//./-}.sslip.io}"
ACCESS_CODE="${ACCESS_CODE:-$(openssl rand -hex 4)}"
cat > .env <<ENV
DOMAIN=$DOMAIN
ACCESS_CODE=$ACCESS_CODE
DEVICE=${DEVICE:-auto}
ENV
chmod 600 .env

if command -v ufw >/dev/null && ufw status | grep -q active; then
  ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw allow 443/udp >/dev/null
fi

echo "==> Construindo e iniciando (primeira vez: 5 a 15 minutos)"
docker compose up -d --build

echo "==> Aguardando o certificado HTTPS"
for i in $(seq 1 90); do
  if curl -fsS "https://$DOMAIN/api/health" >/dev/null 2>&1; then OK=1; break; fi
  sleep 5
done

echo ""
echo "=============================================================="
if [ "${OK:-}" = 1 ]; then
  echo "  Pronto! Abra no celular:   https://$DOMAIN"
else
  echo "  Iniciado, mas o HTTPS ainda não respondeu. Tente em alguns minutos:"
  echo "     https://$DOMAIN"
  echo "  Diagnóstico: cd $APP && docker compose logs caddy api"
  echo "  (verifique se as portas 80 e 443 estão liberadas no painel da VPS)"
fi
echo "  Código de acesso:          $ACCESS_CODE"
echo "=============================================================="
echo "iPhone: Safari > Compartilhar > Adicionar à Tela de Início"
echo "Android: Chrome > menu > Instalar app"
echo "Atualizar depois: rode este mesmo comando novamente."
