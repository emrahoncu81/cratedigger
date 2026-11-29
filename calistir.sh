#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
if [ "$(id -u)" -ne 0 ]; then
    exec sudo "$(pwd)/$(basename -- "$0")" "$@"
fi
mkdir -p data
exec >>data/zamanlayici.log 2>&1
printf '\n[%s] cratedigger - aylik tur\n' "$(date '+%Y-%m-%d %H:%M:%S %z')"
docker compose run --rm cratedigger "$@"
