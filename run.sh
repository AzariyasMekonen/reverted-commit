#!/bin/sh
# run.sh — stand up the staging API.
set -e
cd "$(dirname "$0")"
[ -f handout/nightfall-utils-workstation.tar.gz ] || ./build.sh
docker compose up --build
