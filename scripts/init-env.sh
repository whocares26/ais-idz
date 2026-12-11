#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
set -o noclobber
{
  for key in POSTGRES_PASSWORD SOURCE_KEY LIVE_SOURCE_KEY; do
    printf '%s=%s\n' "$key" "$(openssl rand -hex 24)"
  done
  printf '%s\n' 'ADMIN_PASSWORD=123' 'ANALYST_PASSWORD=123'
  printf 'ARTIFACT_UID=%s\nARTIFACT_GID=%s\n' "$(id -u)" "$(id -g)"
  printf 'DEMO_CLOCK_ORIGIN=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '%s\n' 'WEB_PORT=18080' 'OBSERVATION=2026-12-01T12:00:00Z'
} > .env
mkdir -p tender-artifacts
