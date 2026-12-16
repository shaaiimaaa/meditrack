# syntax=docker/dockerfile:1
#
# Multi-stage build for the MediTrack Python (FastAPI) backend.
#   builder -> installs the dependencies into a virtualenv
#   runtime -> python:3.12-slim with the venv and app code only
#
# Build from the repository root:  docker build -t monapp:0.1.0 .

############################
# Stage 1: builder
############################
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Isolated virtualenv that we copy into the runtime stage
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /build

# Requirements first so the dependency layer is cached across code changes
COPY app/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

############################
# Stage 2: runtime
############################
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Apply Debian security updates at build time, then create a dedicated
# non-root user with a fixed UID/GID (no login shell, no home directory).
RUN apt-get update && \
    apt-get upgrade -y --no-install-recommends && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin appuser

# Only the virtualenv built in stage 1 (no compilers, no pip cache)
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=10001:10001 app/main.py ./

# Never run as root (uid 0); matches runAsNonRoot in k8s/app-deployment.yaml
USER 10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
