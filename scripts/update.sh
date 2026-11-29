#!/usr/bin/env bash
#
# Обновление установки до свежего master:
#   бэкап базы → git pull → сборка образов → миграции → перезапуск → проверка.
#
# Порядок важен: миграции лежат ВНУТРИ образа backend, поэтому alembic
# запускается после сборки. Если запустить его до сборки, старый образ
# не увидит новых миграций и молча ничего не применит.
#
# Какие compose-файлы использовать, берётся из .env:
#   DEPLOY_COMPOSE_FILES='-f docker-compose.prod.yml -f docker-compose.corp.yml'
# (по умолчанию — только docker-compose.prod.yml, как на ozenlms.kz).
#
# Запуск из корня репозитория на сервере:  ./scripts/update.sh

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

set -a
# shellcheck disable=SC1091
. ./.env
set +a
C="docker compose ${DEPLOY_COMPOSE_FILES:--f docker-compose.prod.yml}"

step() { printf '\n== %s\n' "$*"; }

step "Бэкап базы"
./scripts/backup_db.sh | tail -1

step "Код"
before=$(git rev-parse --short HEAD)
git pull -q origin master --no-edit
after=$(git rev-parse --short HEAD)
echo "$before → $after"
git log --oneline "$before..$after" | head -20 || true

step "Сборка"
$C build backend frontend 2>&1 | tail -2

step "Миграции"
$C run --rm --no-deps backend alembic upgrade head 2>&1 | grep -E "Running upgrade|ERROR|Error" || echo "новых миграций нет"

step "Перезапуск"
$C up -d 2>&1 | tail -3

step "Проверка"
for _ in $(seq 1 60); do
  if curl -sf -o /dev/null http://localhost/api/v1/public/config; then
    echo "API отвечает"
    $C exec -T db psql -U "$POSTGRES_USER" "$POSTGRES_DB" -tAc "select 'версия базы: ' || version_num from alembic_version"
    exit 0
  fi
  sleep 3
done
echo "API не ответил за 3 минуты — смотрите: $C logs --tail 50 backend" >&2
exit 1
