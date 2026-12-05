#!/bin/sh
# Container entrypoint: apply DB migrations, then start the API server.
# Use installed dependencies; never resolve or install packages at startup.
# Do not serve requests against a schema whose migration failed.

i=1
while [ $i -le 3 ]; do
    alembic upgrade head && break
    echo "[warn] alembic attempt $i/3 failed"
    i=$((i + 1))
    [ $i -le 3 ] && sleep 5
done

if [ "$i" -gt 3 ]; then
    echo "[error] migrations failed; API startup aborted" >&2
    exit 1
fi

exec uvicorn driftguard.main:app --host 0.0.0.0 --port 8000 --timeout-keep-alive 75
