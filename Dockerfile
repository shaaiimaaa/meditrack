# Image MediTrack, construite en deux étapes.
# Images de base Chainguard (cgr.dev) : minimales, mises à jour en continu,
# sans shell ni gestionnaire de paquets dans l'image finale, et hors Docker Hub.

# --- Étape 1 : installation des dépendances (image -dev, qui contient pip) ---
FROM cgr.dev/chainguard/python:latest-dev AS build
USER root
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --target /deps -r requirements.txt

# --- Étape 2 : image finale minimale ---
FROM cgr.dev/chainguard/python:latest
WORKDIR /app
COPY --from=build /deps /deps
COPY app ./app
COPY openapi.yaml .
ENV PYTHONPATH=/deps \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
EXPOSE 8080
# Correction F2 : utilisateur non privilégié explicite (65532 = « nonroot » de Chainguard).
USER 65532:65532
ENTRYPOINT ["/usr/bin/python", "-m", "app.serve"]
