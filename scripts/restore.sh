#!/usr/bin/env bash
# Usage: scripts/restore.sh backups/FILE.dump   (REPLACES the current database)
set -euo pipefail
[ -f "${1:-}" ] || { echo "Give a backup file"; exit 1; }
read -rp "This replaces the database. Type yes: " ok
[ "$ok" = yes ] || exit 1
c="docker compose -f docker-compose.prod.yml"
$c stop api
$c exec -T db pg_restore -U tradepilot -d tradepilot --clean --if-exists --single-transaction < "$1"
$c start api
