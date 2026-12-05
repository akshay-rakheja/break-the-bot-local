#!/bin/sh
# Make the SQLite directory writable by the app user, then drop root for good.
set -e
DB_DIR=$(dirname "${BTB_DB_PATH:-/data/attempts.db}")
if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DB_DIR"
  chown -R app:app "$DB_DIR"
  exec setpriv --reuid=app --regid=app --init-groups --inh-caps=-all -- "$@"
fi
exec "$@"
