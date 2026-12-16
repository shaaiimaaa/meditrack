# Image MediTrack, construite en deux étapes.
# Les images de base ne viennent pas de Docker Hub (limite de téléchargements) :
# Python officiel via le miroir public AWS, image finale distroless de Google.

# --- Étape 1 : installation des dépendances ---
FROM public.ecr.aws/docker/library/python:3.11-slim-bookworm AS build
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --target /deps -r requirements.txt

# --- Étape 2 : image finale minimale (pas de shell, pas de gestionnaire de paquets) ---
# FAILLE F2 (mauvaise configuration) : l'image tourne en root (aucun USER).
FROM gcr.io/distroless/python3-debian12
WORKDIR /app
COPY --from=build /deps /deps
COPY app ./app
COPY openapi.yaml .
ENV PYTHONPATH=/deps \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["-m", "app.serve"]
