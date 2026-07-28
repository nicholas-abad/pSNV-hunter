# Use an official lightweight Python image.
# NOTE: must satisfy `requires-python` in pyproject.toml, or `uv sync` will fail.
FROM python:3.13-slim

# Bring in the uv binary. uv is the only supported installer for this project.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Build tooling for dependencies that ship no wheel. dash-bio depends on parmed,
# which has no wheel and is compiled from source with g++ -- removing these makes
# `uv sync` fail.
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    make \
    libffi-dev \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/pSNV-hunter

# Resolve dependencies before copying the source, so editing the app does not
# invalidate the (slow, parmed-compiling) dependency layer.
# --frozen fails loudly if uv.lock is out of date with pyproject.toml rather than
# silently resolving something else.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-default-groups

# The application itself, from the build context. This used to `git clone` the
# repository from GitHub, which meant the image was built from whatever was on
# main rather than from the checkout being built -- so a change could not be
# tested before merging it, and the image was not reproducible.
COPY . .

# Bind to all interfaces so that `docker run -p 8050:8050` reaches the app.
# PSNV_DEBUG is deliberately left unset: debug mode serves the Werkzeug console,
# which permits arbitrary code execution to anyone who can reach the port.
#
# pSNV Hunter keeps uploaded data in process-wide state and is intended for a
# single researcher -- see "Scope and intended use" in README.md. Publish this
# port on a trusted machine only, never to a shared network.
ENV PSNV_HOST=0.0.0.0
ENV PSNV_PORT=8050

EXPOSE 8050

CMD ["uv", "run", "--frozen", "--no-default-groups", "python", "src/run_visualization_tool.py"]
