"""Settings every API test shares, also when run from apps/api, as `make mutation` does."""

import os

# Tests of other behaviour run without tokens; test_auth.py turns authentication on.
os.environ["IMG_CLASSIFIER_AUTH_DISABLED"] = "true"
