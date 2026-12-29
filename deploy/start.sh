#!/bin/bash
set -eu

mkdir -p /tmp/pg /tmp/mongo /app/.cache
chown postgres /tmp/pg
chown mongodb /tmp/mongo
chown nobody /app/.cache

PG="$(ls -d /usr/lib/postgresql/*/bin)"
gosu postgres "$PG/initdb" -D /tmp/pg -U repair --auth=trust -E UTF8 >/dev/null
gosu postgres "$PG/pg_ctl" -D /tmp/pg -l /tmp/pg/log -w start -o \
  "-c listen_addresses=127.0.0.1 -c shared_buffers=16MB -c max_connections=10 -c fsync=off -c timezone=Asia/Kolkata"
createdb -h 127.0.0.1 -U repair repair
createdb -h 127.0.0.1 -U repair repair_test

gosu mongodb mongod --dbpath /tmp/mongo --bind_ip 127.0.0.1 --wiredTigerCacheSizeGB 0.25 --fork --logpath /tmp/mongo/log --quiet

export DATABASE_URL=postgresql://repair@127.0.0.1:5432/repair
export TEST_DATABASE_URL=postgresql://repair@127.0.0.1:5432/repair_test
export MONGO_URL=mongodb://127.0.0.1:27017
export HOME=/tmp

exec gosu nobody uvicorn --factory repair_agent.web:create_app --host 0.0.0.0 --port "${PORT:-10000}"
