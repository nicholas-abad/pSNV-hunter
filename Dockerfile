# Use an official lightweight Python image.
# NOTE: must satisfy `requires-python` in pyproject.toml, or `uv sync` will fail.
FROM python:3.13-slim

# Bring in the uv binary. uv is the only supported installer for this project.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Install system dependencies required for building packages
RUN apt-get update && apt-get install -y \
    git \
    gcc \
    g++ \
    make \
    libffi-dev \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory inside the container
WORKDIR /app

# Clone the GitHub repository
RUN git clone https://github.com/nicholas-abad/pSNV-hunter.git /app/pSNV-hunter

# Change working directory to the cloned repo
WORKDIR /app/pSNV-hunter

# Set up an entrypoint script to pull updates before running the app
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Install dependencies from uv.lock. --frozen fails loudly if the lockfile is
# out of date with pyproject.toml rather than silently resolving something else.
RUN uv sync --frozen --no-default-groups

# Bind to all interfaces so that `docker run -p 8050:8050` reaches the app.
# PSNV_DEBUG is deliberately left unset: debug mode serves the Werkzeug console,
# which permits arbitrary code execution to anyone who can reach the port.
ENV PSNV_HOST=0.0.0.0
ENV PSNV_PORT=8050

# Expose the port used by the app
EXPOSE 8050

# Run the entrypoint script, which pulls the latest code and starts the app
ENTRYPOINT ["/entrypoint.sh"]
