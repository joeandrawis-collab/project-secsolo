# Dockerfile
# ─────────────────────────────────────────────────────────────
# Multi-stage build:
#   stage 1 (builder) — install Python deps into a venv
#   stage 2 (runtime) — lean final image with just what's needed
# ─────────────────────────────────────────────────────────────

# ── Stage 1: builder ─────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# System deps needed to compile some Python packages
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libxml2-dev \
        libxslt1-dev \
        zlib1g-dev \
        libjpeg-dev \
        git \
    && rm -rf /var/lib/apt/lists/*

# Create an isolated venv
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy and install Python requirements first (layer-cache friendly)
COPY requirements.txt .
RUN pip install --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime ─────────────────────────────────────────
FROM python:3.12-slim AS runtime

LABEL maintainer="SBOM Generator Team" \
      description="SBOM Generator CLI — scan, generate SBOMs, check CVEs"

# Runtime system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        graphviz \
        libxml2 \
        libxslt1.1 \
    && rm -rf /var/lib/apt/lists/*

# Copy the venv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Copy project source
COPY . .

# Output directory (mount a host volume here to retrieve generated files)
RUN mkdir -p /app/output
VOLUME ["/app/output"]

# Default entry point — runs the CLI
ENTRYPOINT ["python", "main.py"]

# Default command shows help if nothing is passed
CMD ["--help"]