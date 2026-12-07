#!/usr/bin/env bash
# Nightly mongodump: one compressed archive per database in $BACKUP_DIR. JetBackup then copies that folder off the server.
# Works with Atlas or a local MongoDB. Reads deploy/.env; the connection string is never put on the command line of the host.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
URL="${BACKUP_MONGO_URL:-$MONGO_URL}"
DIR="${BACKUP_DIR:-/var/backups/modid}"
KEEP="${BACKUP_KEEP_DAYS:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
umask 077; mkdir -p "$DIR"
fail=0
for DB in ${BACKUP_DBS:-prod_db card_web}; do
  OUT="$DIR/${DB}-${STAMP}.archive.gz"
  if docker run --rm -e URL="$URL" -v "$DIR":/out mongo:7 \
       sh -c "mongodump --uri=\"\$URL\" --db=$DB --archive=/out/$(basename "$OUT") --gzip --quiet" && [ -s "$OUT" ]; then
    echo "$(date -Is) ok   $OUT ($(du -h "$OUT" | cut -f1))"
  else
    echo "$(date -Is) FAIL $DB"; rm -f "$OUT"; fail=1
  fi
done
find "$DIR" -name '*.archive.gz' -mtime +"$KEEP" -delete
exit $fail
