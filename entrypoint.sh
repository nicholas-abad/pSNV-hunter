#!/bin/sh

# Navigate to the repository inside the container
cd /app/pSNV-hunter || exit

# Pull the latest changes from GitHub
echo "Pulling latest changes from GitHub..."
git pull origin main

# Re-sync dependencies. The pull above can advance pyproject.toml/uv.lock past
# what was installed at image build time, which would otherwise leave the app
# running against missing or stale packages.
echo "Syncing dependencies..."
uv sync --frozen --no-default-groups

# Start the application
echo "Starting application..."
uv run python src/run_visualization_tool.py