#!/usr/bin/env bash
# Starts the app and a PUBLIC ngrok tunnel together.
cd "$(dirname "$0")"
if [ -f .env ]; then set -a; . ./.env; set +a; fi
echo "WARNING: Standup Studio has no login. Anyone who gets the ngrok link can use it,"
echo "including watching your videos and running renders on this computer."
read -r -p "Type YES to open the public link: " answer
[ "$answer" = "YES" ] || exit 0
./run.sh &
sleep 8
if [ -z "$NGROK_DOMAIN" ]; then ngrok http "${STUDIO_PORT:-7860}"; else ngrok http --url="$NGROK_DOMAIN" "${STUDIO_PORT:-7860}"; fi
