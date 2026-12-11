#!/usr/bin/env bash
# Write the settings of the local Keycloak stack, with random secrets, once.
# Usage: generate-local-env.sh <file>

set -euo pipefail

ENV_FILE="$1"
if [[ -e "$ENV_FILE" ]]; then
  exit 0
fi

secret() { openssl rand -hex 16; }

umask 077
cat > "$ENV_FILE" <<VALUES
IMG_CLASSIFIER_PUBLIC_URL=https://localhost
IMG_CLASSIFIER_OIDC_ISSUER_URL=https://localhost:8443/realms/cnn-image-classifier-local
IMG_CLASSIFIER_OIDC_CLIENT_ID=cnn-image-classifier-ui
IMG_CLASSIFIER_OIDC_CLIENT_SECRET=$(secret)
IMG_CLASSIFIER_OIDC_COOKIE_SECRET=$(secret)
IMG_CLASSIFIER_SERVICE_CLIENT_SECRET=$(secret)
IMG_CLASSIFIER_LOCAL_PASSWORD=$(secret)
IMG_CLASSIFIER_LOCAL_ADMIN_PASSWORD=$(secret)
VALUES
echo "Wrote $ENV_FILE (sign in as viewer or creator with IMG_CLASSIFIER_LOCAL_PASSWORD)"
