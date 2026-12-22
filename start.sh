#!/usr/bin/env bash
# Starts Wanga Nègès Studio: prepares Python and Angular, then opens the app.
#
#   ./start.sh          the first start takes some minutes (it downloads about 1 GB)
#   PORT=8001 ./start.sh   if another program uses port 8000
set -euo pipefail
cd "$(dirname "$0")"
port="${PORT:-8000}"
url="http://localhost:$port"

fail() { echo; echo "$1" >&2; exit 1; }
show() { if command -v open >/dev/null; then open "$url"; elif command -v xdg-open >/dev/null; then xdg-open "$url" >/dev/null 2>&1 || true; fi; }

if curl -fs -o /dev/null "$url/api/training"; then
  echo "The studio is already running: $url"
  show
  exit
fi

# 1. Python, in a folder of its own (.venv)
if [ ! -x .venv/bin/python ]; then
  python=""
  for name in python3.13 python3.12 python3.14 python3; do
    if command -v "$name" >/dev/null && "$name" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
      python="$name"
      break
    fi
  done
  [ -n "$python" ] || fail "Python 3.12 or newer is missing. On a Mac: brew install python@3.13"
  "$python" -m venv .venv
fi
needed="$(cat voice/requirements.txt voice/requirements-train.txt)"
if [ "$needed" != "$(cat .venv/installed.txt 2>/dev/null)" ]; then
  echo "Installing the Python tools (about 1 GB, only the first time) ..."
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r voice/requirements-train.txt
  echo "$needed" > .venv/installed.txt
fi

# 2. Angular
command -v node >/dev/null || fail "Node is missing. On a Mac: brew install node"
node -e 'const [a, b, c] = process.versions.node.split(".").map(Number);
  process.exit(a >= 26 || (a === 24 && b >= 15) || (a === 22 && (b > 22 || (b === 22 && c >= 3))) ? 0 : 1)' ||
  fail "Node $(node --version) does not fit. The app needs 22.22.3, 24.15, or 26 and newer. On a Mac: brew upgrade node"
pnpm=(pnpm)
command -v pnpm >/dev/null || pnpm=(npx --yes pnpm@10.15.0)
echo "Building the app ..."
(cd studio && "${pnpm[@]}" install --frozen-lockfile --silent && "${pnpm[@]}" --silent build >/dev/null) ||
  fail "The app could not be built. To see why: cd studio && pnpm build"

# 3. Start, and open the browser as soon as the studio answers
(for _ in $(seq 60); do
  if curl -fs -o /dev/null "$url/api/training"; then show; break; fi
  sleep 0.5
done) &
exec .venv/bin/python -m voice.studio --port "$port"
