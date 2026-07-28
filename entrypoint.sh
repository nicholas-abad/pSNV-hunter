#!/bin/sh
#
# Kept for anyone invoking the image via this script. The Dockerfile's CMD starts
# the app directly, so this is no longer the entrypoint.
#
# It used to `git pull origin main` on every container start, which meant a
# container did not run the code it was built from -- restarting it could change
# the application. The image is now built from its own source, so there is
# nothing to pull.

set -e

cd /app/pSNV-hunter

echo "Starting application..."
exec uv run --frozen --no-default-groups python src/run_visualization_tool.py