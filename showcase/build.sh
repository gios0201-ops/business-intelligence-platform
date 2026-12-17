#!/usr/bin/env bash
# Build from a temporary, password-protected loopback database. Reuse no existing DB or uploads.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
dest="$root/artifacts/guest"
if [[ -e "$dest" ]]; then echo "Move artifacts/guest before rebuilding." >&2; exit 1; fi
for bin in git pnpm uv initdb postgres; do command -v "$bin" >/dev/null || { echo "Missing $bin" >&2; exit 2; }; done
tmp=$(mktemp -d /tmp/nova.XXXXXXXX)
cleanup(){
  if [[ -n ${pid:-} ]]; then kill -INT "$pid" 2>/dev/null || true; wait "$pid" || true; fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
store=$(dirname "$(pnpm store path)")
mkdir "$tmp/ui" "$tmp/uploads"
cp -R frontend/{index.html,package.json,pnpm-lock.yaml,public,src,tsconfig.json,vite.config.ts} "$tmp/ui/"
(
  cd "$tmp/ui"
  git apply "$root/showcase/readonly.patch"
  cp -R "$root/showcase/overlay/." .
  pnpm install --frozen-lockfile --store-dir "$store"
  pnpm exec tsc --noEmit -p tsconfig.guest.json
  pnpm exec vite build
)
export PGPASSWORD=$(python3 -c 'import secrets;print(secrets.token_hex(24))')
export PGPORT=$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
printf '%s\n' "$PGPASSWORD" > "$tmp/pw"
initdb -D "$tmp/db" -U nova --pwfile="$tmp/pw" -A scram-sha-256 --locale=C.UTF-8 --encoding=UTF8 >/dev/null
postgres -D "$tmp/db" -p "$PGPORT" -c listen_addresses=127.0.0.1 -c unix_socket_directories=''  -c jit=off >"$tmp/postgres.log" 2>&1 &
pid=$!
export APP_ENV=development DEV_LOGIN_ENABLED=true AUTH_MAIL_PROVIDER=console IMPORT_STORAGE_DIR="$tmp/uploads"
export APP_TRUSTED_ORIGINS=http://127.0.0.1:5180
export AUTH_OTP_HMAC_SECRET="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
export DATABASE_URL="postgresql+psycopg://nova@127.0.0.1:$PGPORT/nova_demo"
export NOVA_BUILD="$tmp"
(
  cd backend
  uv sync --frozen
  export PATH="$PWD/.venv/bin:$PATH"
  python - <<'PY'
import os, time, psycopg
for _ in range(100):
    try:
        db = psycopg.connect(host='127.0.0.1', port=os.environ['PGPORT'], user="nova", dbname="postgres", autocommit=True)
        break
    except psycopg.OperationalError:
        time.sleep(0.1)
else:
    raise RuntimeError("Ephemeral PostgreSQL did not start")
with db:
    db.execute("CREATE DATABASE nova_demo")
PY
  alembic upgrade head
  python -m app.demo
  PYTHONPATH=. python "$root/showcase/export.py"
)
cp LICENSE "$tmp/ui/dist/LICENSE.txt"
cp NOTICE "$tmp/ui/dist/NOTICE.txt"
echo 'Read-only web edition with snapshots from the demo database and no administrative interface.' >>"$tmp/ui/dist/NOTICE.txt"
mkdir -p "$root/artifacts"
mv "$tmp/ui/dist" "$dest"
echo "Ready for review in artifacts/guest"
