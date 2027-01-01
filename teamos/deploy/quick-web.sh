#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Shows a change to the web app on a running local installation without building its image: builds the web app
# on this machine with the build arguments of apps/web/Dockerfile.web, and copies the built files into the
# running web container. About a minute, and nothing is fetched from the npm registry.
#
# It is for looking at a change. The container has its image's files again as soon as it is recreated
# (docker compose up after a new image or a changed setting), so build the image with build-images.sh before
# anything is deployed or handed over.
#
# Usage: teamos/deploy/quick-web.sh [container]
#   teamos/deploy/quick-web.sh                the web container of the "teamos" Compose project
#   teamos/deploy/quick-web.sh other-web-1    another installation's web container
set -euo pipefail

container=${1:-teamos-web-1}
html=/usr/share/caddy/html

cd "$(git rev-parse --show-toplevel)"

if ! command -v pnpm >/dev/null; then
  echo "pnpm is not on the PATH: the build runs each package's build script with it." >&2
  exit 1
fi
if [ "$(docker inspect --format '{{.State.Running}}' "$container" 2>/dev/null)" != "true" ]; then
  echo "The container \"$container\" is not running: start the installation first (README.md)." >&2
  exit 1
fi

# The build arguments of apps/web/Dockerfile.web at their defaults, which is how build-images.sh builds the image.
export VITE_API_BASE_URL="" VITE_WEB_BASE_URL=""
export VITE_ADMIN_BASE_URL="" VITE_ADMIN_BASE_PATH="/god-mode"
export VITE_LIVE_BASE_URL="" VITE_LIVE_BASE_PATH="/live"
export VITE_SPACE_BASE_URL="" VITE_SPACE_BASE_PATH="/spaces"
export TURBO_TELEMETRY_DISABLED=1

echo "Building the web app"
./node_modules/.bin/turbo run build --filter=web

# Copied beside the served folder first, then swapped in, so the pages are never served half copied.
echo "Copying it into $container"
docker exec "$container" rm -rf "$html.new" "$html.old"
docker cp --quiet apps/web/build/client "$container:$html.new"
docker exec "$container" sh -c "mv $html $html.old && mv $html.new $html && rm -rf $html.old"

echo "Done. Reload the page: the browser keeps the build it has until then."
