#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${DATABASE_URL:-}" ]]; then
    umask 077
    mkdir -p instance/socket
    chmod 700 instance instance/socket
    data="$PWD/instance/pgdata"
    sock="$PWD/instance/socket"
    if [[ ! -f "$data/PG_VERSION" ]]; then
        initdb -D "$data" --encoding=UTF8 --locale=C --auth-local=peer --auth-host=scram-sha-256 >/dev/null
    fi
    if ! pg_ctl -D "$data" status >/dev/null; then
        pg_ctl -D "$data" -l "$PWD/instance/postgres.log" \
            -o "-c listen_addresses='' -k '$sock' -p 55432" -w start
    fi
    if ! psql -X -h "$sock" -p 55432 -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='deskforge'" | grep -qx 1; then
        createdb -h "$sock" -p 55432 deskforge
    fi
fi
.venv/bin/python database.py
