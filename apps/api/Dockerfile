# ── Stage 1: Python deps ───────────────────────────────────────────────────
FROM python:3.12-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_SYSTEM_PYTHON=1

# Pin the build tool and install its official wheel without requiring GHCR access.
RUN pip install --no-cache-dir uv==0.13.6

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY alembic.ini ./
COPY driftguard ./driftguard
# Install the existing locked dependencies into the system prefix copied below.
RUN uv export --frozen --no-dev --no-emit-project -o /tmp/requirements.txt \
    && uv pip install --system --no-deps -r /tmp/requirements.txt \
    && uv pip install --system --no-deps .

# ── Stage 2: Runtime tools ─────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

ARG TARGETARCH

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Minimal system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates git unzip \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --no-create-home appuser

# Terraform
ARG TF_VERSION=1.9.8
RUN curl -fsSL "https://releases.hashicorp.com/terraform/${TF_VERSION}/terraform_${TF_VERSION}_linux_${TARGETARCH}.zip" -o /tmp/tf.zip \
    && unzip -d /usr/local/bin /tmp/tf.zip \
    && rm /tmp/tf.zip \
    && terraform version

# Infracost
RUN curl -fsSL "https://github.com/infracost/infracost/releases/latest/download/infracost-linux-${TARGETARCH}.tar.gz" \
    | tar xz -C /tmp \
    && mv "/tmp/infracost-linux-${TARGETARCH}" /usr/local/bin/infracost \
    && infracost --version

# Copy installed Python packages from builder
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

WORKDIR /app
COPY --from=builder /app /app
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh && chown -R appuser:appuser /app

USER appuser

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=5 \
    CMD curl -fs http://localhost:8000/api/v1/health || exit 1

EXPOSE 8000
# Run DB migrations before starting the server (start.sh applies `alembic
# upgrade head`, then exec's uvicorn). Previously the CMD invoked uvicorn
# directly, so migrations never ran on deploy and the live schema drifted
# behind the code.
CMD ["./start.sh"]
