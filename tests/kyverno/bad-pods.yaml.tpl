# Deliberately non-compliant pods used to prove each Kyverno Enforce policy
# rejects what it is supposed to reject. They must NOT be applied as part of
# the normal deployment.
#
#   kubectl apply -f tests/kyverno/bad-pods.yaml.tpl
#
# Each pod violates exactly one rule so the rejection message is unambiguous.
---
# Violates: disallow-root-user (runs as uid 0 / runAsNonRoot false)
apiVersion: v1
kind: Pod
metadata:
  name: bad-root
  namespace: app
  labels:
    app: test-bad
spec:
  containers:
    - name: bad-root
      image: busybox:1.36
      command: ["sh", "-c", "id; sleep 3600"]
      securityContext:
        runAsNonRoot: false
        runAsUser: 0
        privileged: false
        allowPrivilegeEscalation: false
        capabilities:
          drop: ["ALL"]
      resources:
        requests:
          cpu: 10m
          memory: 16Mi
        limits:
          cpu: 50m
          memory: 32Mi
---
# Violates: disallow-privileged-containers
apiVersion: v1
kind: Pod
metadata:
  name: bad-privileged
  namespace: app
  labels:
    app: test-bad
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
  containers:
    - name: bad-privileged
      image: busybox:1.36
      command: ["sh", "-c", "sleep 3600"]
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        privileged: true
        allowPrivilegeEscalation: true
        capabilities:
          drop: ["ALL"]
      resources:
        requests:
          cpu: 10m
          memory: 16Mi
        limits:
          cpu: 50m
          memory: 32Mi
---
# Violates: require-resource-limits
apiVersion: v1
kind: Pod
metadata:
  name: bad-no-limits
  namespace: app
  labels:
    app: test-bad
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
  containers:
    - name: bad-no-limits
      image: busybox:1.36
      command: ["sh", "-c", "sleep 3600"]
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        privileged: false
        allowPrivilegeEscalation: false
        capabilities:
          drop: ["ALL"]
---
# Violates: disallow-latest-tag (explicit latest tag)
apiVersion: v1
kind: Pod
metadata:
  name: bad-latest-tag
  namespace: app
  labels:
    app: test-bad
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
  containers:
    - name: bad-latest-tag
      image: busybox:latest
      command: ["sh", "-c", "sleep 3600"]
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        privileged: false
        allowPrivilegeEscalation: false
        capabilities:
          drop: ["ALL"]
      resources:
        requests:
          cpu: 10m
          memory: 16Mi
        limits:
          cpu: 50m
          memory: 32Mi
