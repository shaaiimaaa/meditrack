"""MediTrack backend - base FastAPI application.

The health endpoint is used by the Docker HEALTHCHECK and by the Kubernetes
readiness/liveness probes. Business modules are added by the team on top of
this entrypoint; keep the ASGI target ``main:app`` or update the CMD in the
Dockerfile.
"""

from fastapi import FastAPI

app = FastAPI(title="MediTrack", version="0.1.0")


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "meditrack", "version": "0.1.0"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
