#!/usr/bin/env bash
# Cluster Kubernetes éphémère (k3s) pour le pipeline : environnement dédié,
# détruit à la fin du job. Les images système viennent de l'archive officielle
# de k3s sur GitHub (pas de Docker Hub). k3s applique les NetworkPolicies.
set -euo pipefail
VERSION=$(curl -fsSL -o /dev/null -w '%{url_effective}' https://update.k3s.io/v1-release/channels/stable | sed 's#.*/##')
echo "Version de k3s : $VERSION"
sudo mkdir -p /var/lib/rancher/k3s/agent/images/
sudo curl -fsSL -o /var/lib/rancher/k3s/agent/images/k3s-airgap-images-amd64.tar.zst \
  "https://github.com/k3s-io/k3s/releases/download/${VERSION/+/%2B}/k3s-airgap-images-amd64.tar.zst"
curl -fsSL https://get.k3s.io | INSTALL_K3S_VERSION="$VERSION" \
  INSTALL_K3S_EXEC="--disable traefik --disable metrics-server --write-kubeconfig-mode 644" sh -
for _ in $(seq 1 90); do
  kubectl get nodes 2>/dev/null | grep -q " Ready" && break
  sleep 2
done
kubectl get nodes -o wide
# k3s crée CoreDNS quelques secondes après le démarrage : on attend qu'il existe.
for _ in $(seq 1 90); do
  kubectl -n kube-system get deployment coredns >/dev/null 2>&1 && break
  sleep 2
done
kubectl -n kube-system wait --for=condition=Available deployment/coredns --timeout=180s
