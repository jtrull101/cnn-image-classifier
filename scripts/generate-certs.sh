#!/usr/bin/env bash
# Generate the TLS files for local development: nginx's certificate, and a private CA with the
# certificate of the local Keycloak. For production, use real certificates.
# IMG_CLASSIFIER_TLS_CERTS_DIR and IMG_CLASSIFIER_KEYCLOAK_CERTS_DIR override where they go.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CERTS_DIR="${IMG_CLASSIFIER_TLS_CERTS_DIR:-$ROOT/nginx/certs}"
KEYCLOAK_DIR="${IMG_CLASSIFIER_KEYCLOAK_CERTS_DIR:-$ROOT/keycloak/certs}"
DAYS=365
mkdir -p "$CERTS_DIR" "$KEYCLOAK_DIR"

openssl req -x509 -nodes -days "$DAYS" -newkey rsa:2048 \
  -keyout "$CERTS_DIR/key.pem" \
  -out "$CERTS_DIR/cert.pem" \
  -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

openssl req -x509 -nodes -days "$DAYS" -newkey rsa:2048 \
  -subj "/CN=Classifier local CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -keyout "$KEYCLOAK_DIR/ca.key" -out "$KEYCLOAK_DIR/ca.crt"
openssl req -x509 -nodes -days "$DAYS" -newkey rsa:2048 \
  -subj "/CN=localhost" -CA "$KEYCLOAK_DIR/ca.crt" -CAkey "$KEYCLOAK_DIR/ca.key" \
  -addext "subjectAltName=DNS:localhost,DNS:keycloak,IP:127.0.0.1" \
  -addext "basicConstraints=CA:FALSE" -addext "extendedKeyUsage=serverAuth" \
  -keyout "$KEYCLOAK_DIR/server.key" -out "$KEYCLOAK_DIR/server.crt"
# Keycloak runs as another user, and this throwaway key never leaves the machine.
chmod 644 "$KEYCLOAK_DIR/server.key"

echo "Certificates written to $CERTS_DIR and $KEYCLOAK_DIR"
