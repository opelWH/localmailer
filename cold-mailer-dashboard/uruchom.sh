#!/usr/bin/env sh
# Start panelu na macOS / Linux.
cd "$(dirname "$0")" || exit 1
[ -f .env ] || cp .env.example .env
exec python3 start.py "$@"
