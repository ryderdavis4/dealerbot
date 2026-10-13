#!/usr/bin/env bash
# Render start command. Seeds the persistent disk on first boot, then runs the single-process server
# (web + API + scheduler). Binds 0.0.0.0:$PORT when Render sets PORT; 127.0.0.1:8088 otherwise.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export DEALERBOT_DATA_DIR="${DEALERBOT_DATA_DIR:-/var/data}"
export DEALERBOT_SITE="${DEALERBOT_SITE:-$ROOT/dealer-bot-site}"
export DEALERBOT_STICKER_CACHE="${DEALERBOT_STICKER_CACHE:-$DEALERBOT_DATA_DIR/sticker_cache}"
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
python3 "$ROOT/scripts/seed_data.py"
exec python3 "$ROOT/dealer-bot-data/dealerbot/server.py"
